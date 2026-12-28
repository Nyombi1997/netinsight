"""Tests : interprétation des services clients, contrôles, comparaison et accès."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse

from audit.models import AuditEvent
from core.testing import DemoPortalTestCase
from devices.models import Device

from . import service_inventory
from .masking import mask_config
from .models import ConfigVersion
from .services import CHECKS, checks, compare_services, read_services

JUNOS = """## Last commit: 2026-12-23 09:10:02 UTC by noc1
system {
    host-name PE-TEST;
}
snmp {
    community CANARI-SECRET {
        authorization read-only;
    }
}
interfaces {
    xe-0/0/9 {
        description "{CLIENT A |cid=LCD00001001|Mbps=20|loc=SITE-A|note=DIA}";
        unit 0 {
            description "{CLIENT A |cid=LCD00001001|Mbps=20|loc=SITE-A|note=DIA}";
            family inet {
                filter {
                    input LIMITE-A;
                    output LIMITE-A;
                }
                address 192.0.2.1/30;
            }
        }
    }
    xe-0/0/10 {
        description "TRUNK vers SITE-B";
        inactive: unit 200 {
            description "{CLIENT B |cid=LCD00001002|Mbps=1,5|loc=SITE-B|note=L2VPN}";
            vlan-id 200;
        }
        unit 300 {
            description "{CLIENT C |cid=INCONNU|Mbps=10|note=DIA}";
            vlan-tags outer 300 inner 12;
            family inet {
                policer {
                    input POLICER-50Mbps;
                }
                filter {
                    input PROTECT;
                }
            }
        }
    }
    xe-0/0/11 {
        disable;
        unit 0 {
            description "CLIENT D <=> SITE-D";
        }
    }
    ae0 {
        description "{cat=CORE|link=PE2}";
    }
}
firewall {
    family inet {
        filter LIMITE-A {
            term tout {
                then policer P-A;
            }
        }
        filter PROTECT {
            term ssh {
                then accept;
            }
        }
    }
    policer P-A {
        if-exceeding {
            bandwidth-limit 20m;
            burst-size-limit 15k;
        }
        then discard;
    }
}
"""

CISCO = """policy-map CLIENT-GOLD
 class class-default
  police cir 30000000
!
interface GigabitEthernet0/1
 description {CLIENT E |cid=LUK00002001|Mbps=30|loc=SITE-E|note=DIA}
 switchport access vlan 50
 service-policy input CLIENT-GOLD
 service-policy output CLIENT-GOLD
!
interface GigabitEthernet0/2
 description TRUNK
 service instance 410 ethernet
  description {CLIENT F |cid=LCD00002002|Gbps=1|loc=SITE-F|note=L2VPN}
  encapsulation dot1q 410
  service-policy input 1Gbps
 !
 service instance 420 ethernet
  description {CLIENT G |cid=LCD00002003|Mbps=5|loc=SITE-G|note=DIA}
  shutdown
 !
!
interface GigabitEthernet0/3.77
 description CLIENT H
 encapsulation dot1Q 77
!
interface GigabitEthernet0/4
 description LIEN-SITE-B
 bandwidth 1000
end
"""

HUAWEI = """#
interface GigabitEthernet0/0/3
 description {CLIENT I |cid=LCD00003001|Mbps=10|loc=SITE-I|note=DIA}
 port default vlan 33
 qos lr inbound cir 10240
 qos lr outbound cir 5120
#
"""

JUNOS_SET = """set interfaces ge-0/0/1 unit 5 description "{CLIENT J |cid=LCD00004001|Mbps=50|loc=SITE-J|note=DIA}"
set interfaces ge-0/0/1 unit 5 vlan-id 5
set interfaces ge-0/0/1 unit 5 family inet policer input P50
set interfaces ge-0/0/2 unit 0 description "{CLIENT K |cid=LCD00004002|Mbps=5|loc=SITE-K|note=DIA}"
deactivate interfaces ge-0/0/2 unit 0
set firewall policer P50 if-exceeding bandwidth-limit 50m
"""


def lines(text):
    """Toujours passer par le masquage, comme le portail."""
    return mask_config(text.encode()).lines


def by_name(text):
    return {s.name: s for s in read_services(lines(text))}


class ParserTests(SimpleTestCase):
    def test_junos_hierarchy(self):
        found = by_name(JUNOS)
        self.assertEqual(set(found), {"CLIENT A", "CLIENT B", "CLIENT C", "CLIENT D <=> SITE-D"})
        a = found["CLIENT A"]
        self.assertEqual((a.port, a.unit, a.cid, a.sold, a.limit_in, a.limit_out, a.site, a.kind),
                         ("xe-0/0/9", "0", "1001", 20, 20, 20, "SITE-A", "DIA"))
        self.assertTrue(a.active)
        b = found["CLIENT B"]
        self.assertEqual((b.active, b.sold, b.vlan, b.limit_set), (False, 1.5, "200", False))
        c = found["CLIENT C"]
        self.assertEqual((c.cid, c.reference, c.vlan, c.limit_in, c.limit_out), ("", "INCONNU", "300", 50, None))
        self.assertFalse(found["CLIENT D <=> SITE-D"].active, "le port désactivé coupe ses unités")

    def test_line_number_points_to_the_description(self):
        masked = lines(JUNOS)
        for service in read_services(masked):
            self.assertIn(service.name, masked[service.line - 1])

    def test_cisco(self):
        found = by_name(CISCO)
        self.assertEqual(set(found), {"CLIENT E", "CLIENT F", "CLIENT G", "CLIENT H"})
        e, f, h = found["CLIENT E"], found["CLIENT F"], found["CLIENT H"]
        self.assertEqual((e.cid, e.vlan, e.limit_in, e.limit_out), ("2001", "50", 30, 30))
        self.assertEqual((f.unit, f.sold, f.limit_in, f.vlan), ("410", 1000, 1000, "410"))
        self.assertFalse(found["CLIENT G"].active)
        self.assertEqual((h.port, h.unit, h.vlan, h.structured), ("GigabitEthernet0/3", "77", "77", False))

    def test_huawei_and_junos_set(self):
        i = by_name(HUAWEI)["CLIENT I"]
        self.assertEqual((i.vlan, i.limit_in, i.limit_out), ("33", 10.24, 5.12))
        self.assertEqual(i.limit_label, "10,24 Mbps entrée, 5,12 Mbps sortie")
        found = by_name(JUNOS_SET)
        self.assertEqual((found["CLIENT J"].limit, found["CLIENT J"].vlan), (50, "5"))
        self.assertFalse(found["CLIENT K"].active)

    def test_definition_prevails_over_the_name(self):
        text = CISCO.replace("CLIENT-GOLD", "POLICE-100Mbps")
        self.assertEqual(by_name(text)["CLIENT E"].limit, 30)

    def test_ambiguous_limit_is_not_guessed(self):
        text = CISCO.replace("  police cir 30000000", "  police cir 30000000\n class voix\n  police cir 1000000")
        e = by_name(text)["CLIENT E"]
        self.assertTrue(e.limit_set)
        self.assertIsNone(e.limit)
        self.assertIn("illisible", checks(e))

    def test_unusual_content_does_not_fail(self):
        for text in ("", "}\n}\n", "interfaces {\n}\n", "   x\n y\nz", "set interfaces ge-0/0/0",
                     "interface\n description", "interfaces {\n    description \"{|cid=|Mbps=x}\";\n}"):
            with self.subTest(text=text):
                self.assertIsInstance(read_services(text.split("\n")), list)

    def test_checks(self):
        found = by_name(JUNOS)
        self.assertEqual(checks(found["CLIENT A"]), [])
        self.assertEqual(checks(found["CLIENT A"], {"1001": 2}), ["doublon"])
        self.assertEqual(checks(found["CLIENT B"]), [], "service désactivé")
        self.assertEqual(checks(found["CLIENT C"]), ["cid", "superieure", "site"])
        self.assertEqual(checks(by_name(HUAWEI)["CLIENT I"]), ["inferieure"])
        self.assertEqual(checks(by_name(CISCO)["CLIENT H"]), ["description", "limite"])
        self.assertTrue(set(checks(found["CLIENT C"])) <= set(CHECKS))


class CompareTests(SimpleTestCase):
    def changes(self, old, new):
        return [(c.label, c.service.name, c.before, c.after) for c in compare_services(lines(old), lines(new))]

    def test_identical(self):
        self.assertEqual(self.changes(JUNOS, JUNOS), [])

    def test_speed_limit_and_state(self):
        self.assertEqual(self.changes(HUAWEI, HUAWEI.replace("Mbps=10", "Mbps=20")),
                         [("Débit vendu modifié", "CLIENT I", "10 Mbps", "20 Mbps")])
        self.assertEqual(self.changes(CISCO, CISCO.replace("cir 30000000", "cir 40000000")),
                         [("Limite modifiée", "CLIENT E", "30 Mbps", "40 Mbps")])
        self.assertEqual(self.changes(CISCO, CISCO.replace("  shutdown\n", "")),
                         [("Service réactivé", "CLIENT G", "Désactivé", "Actif")])

    def test_added_removed_replaced_and_moved(self):
        self.assertEqual(self.changes("hostname r1", HUAWEI), [("Nouveau service", "CLIENT I", "", "")])
        self.assertEqual(self.changes(HUAWEI, "hostname r1"), [("Service retiré", "CLIENT I", "", "")])
        replaced = HUAWEI.replace("CLIENT I", "CLIENT Z").replace("3001", "3999")
        self.assertEqual([c[:2] for c in self.changes(HUAWEI, replaced)],
                         [("Nouveau service", "CLIENT Z"), ("Service retiré", "CLIENT I")])
        self.assertEqual(self.changes(HUAWEI, HUAWEI.replace("0/0/3", "0/0/7")),
                         [("Emplacement modifié", "CLIENT I", "GigabitEthernet0/0/3", "GigabitEthernet0/0/7")])


class ServiceViewTests(DemoPortalTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.latest = (ConfigVersion.objects.filter(device__isnull=False, commit__is_reachable=True)
                      .exclude(change_type="deleted").order_by("-committed_at").first())
        cls.device = cls.latest.device
        cls.url = reverse("configurations:services")
        cls.tab = reverse("devices:tab", args=[cls.device.pk, "services"])

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def content(self, text=JUNOS):
        return patch("configurations.gitreader.GitBlobReader.read", return_value=text.encode())

    def test_access_is_restricted(self):
        for user in (self.reader, self.nobody):
            client = self.client_for(user)
            for url in (self.url, self.tab):
                self.assertEqual(client.get(url).status_code, 403)
        self.assertNotContains(self.client_for(self.reader).get(reverse("devices:list")), self.url)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_engineer_sees_services_without_secrets(self):
        client = self.client_for(self.engineer)
        with self.content():
            for url in (self.url, self.tab):
                response = client.get(url)
                self.assertContains(response, "CLIENT A")
                self.assertContains(response, "CID absent ou invalide")
                self.assertNotContains(response, "CANARI-SECRET")
                self.assertIn("no-store", response["Cache-Control"])
        event = AuditEvent.objects.filter(action="view_config", object_type="services").get()
        self.assertNotIn("CLIENT", str(event.details))

    def test_demo_content(self):
        response = self.client_for(self.engineer).get(self.url)
        self.assertContains(response, "CLIENT-")
        self.assertNotContains(response, "LIEN-DEMO")

    def test_filters_and_sort(self):
        client = self.client_for(self.engineer)
        with self.content():
            def names(query):
                return [r.service.name for r in client.get(f"{self.tab}?{query}").context["page_obj"]]
            self.assertEqual(names("etat=desactive"), ["CLIENT B", "CLIENT D <=> SITE-D"])
            self.assertEqual(names("controle=superieure"), ["CLIENT C"])
            self.assertEqual(names("type=L2VPN"), ["CLIENT B"])
            self.assertEqual(names("tri=-vendu")[:3], ["CLIENT A", "CLIENT C", "CLIENT B"])
            self.assertEqual(names("tri=vendu")[-1], "CLIENT D <=> SITE-D", "valeur absente en dernier")
            self.assertEqual(len(names("tri=__class__&controle=x&etat=y")), 4)

    def test_text_search_uses_post_only(self):
        client = self.client_for(self.engineer)
        with self.content():
            found = client.post(self.url, {"q": "client b"}).context
            self.assertEqual({r.service.name for r in found["found"]}, {"CLIENT B"})
            self.assertEqual(client.get(self.url, {"q": "client b"}).context["term"], "")
        self.assertFalse(AuditEvent.objects.filter(details__icontains="client b").exists())

    def test_scope_is_applied(self):
        user = self.make_user("t-perimetre", "Ingénieur")
        from accounts.models import UserProfile
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.allowed_sites.set([self.device.site])
        with self.content():
            rows = self.client_for(user).get(self.url).context["inventory"].rows
        self.assertTrue(rows)
        self.assertEqual({r.device.site_id for r in rows}, {self.device.site_id})
        other = (Device.objects.filter(config_versions__isnull=False).exclude(site=self.device.site).first())
        self.assertEqual(self.client.get(reverse("devices:tab", args=[other.pk, "services"])).status_code, 404)

    def test_blocked_content_is_reported(self):
        with self.content("-----BEGIN RSA PRIVATE KEY-----\nabc"):
            client = self.client_for(self.engineer)
            self.assertContains(client.get(self.url), "Liste incomplète")
            self.assertContains(client.get(self.tab), "Restitution bloquée")

    def test_unavailable_reader_stops_quickly(self):
        from .reader import ReaderUnavailable
        with patch.object(service_inventory, "read_version", side_effect=ReaderUnavailable("x")) as read:
            response = self.client_for(self.engineer).get(self.url)
        self.assertEqual(read.call_count, service_inventory.MAX_CONSECUTIVE_ERRORS)
        self.assertContains(response, "Liste incomplète")

    def test_disabled_reader(self):
        with self.settings(CONFIG_READER_MODE="disabled"):
            self.assertContains(self.client_for(self.engineer).get(self.url), "désactivée")

    def test_audit_failure_refuses_the_page(self):
        client = self.client_for(self.engineer)
        with patch("audit.services.log_event", return_value=None):
            for url in (self.url, self.tab):
                self.assertEqual(client.get(url).status_code, 403)

    def test_comparison_lists_service_changes(self):
        def read(_self, commit, *_args):
            text = JUNOS if commit == self.latest.commit.hash else JUNOS.replace("Mbps=20", "Mbps=10")
            return text.encode()
        with patch("configurations.gitreader.GitBlobReader.read", read):
            response = self.client_for(self.engineer).get(
                reverse("devices:tab", args=[self.device.pk, "comparaison"]), {"a": self.latest.pk})
        self.assertContains(response, "Débit vendu modifié")
        self.assertEqual([(c.before, c.after) for c in response.context["service_changes"]],
                         [("10 Mbps", "20 Mbps")])

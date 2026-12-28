"""Tests de la lecture métier, sur le format réel d'Oxidized avec des valeurs fictives."""

from django.test import SimpleTestCase

from .insights import compare_configurations, header_index, without_header
from .masking import mask_config
from .services import compare_services, read_services

BASE = """# Chassis                                AB0001            ACX710
#   MIC 0
#     PIC 0                 BUILTIN      BUILTIN           ACX710 PIC
#       Xcvr 5     REV 01   740-000001   SP0000000005      SFP-LX10
# error: syntax error, expecting <command>: license
#
## Last commit: 2026-12-21 13:32:19 CAT by agent.un
version 20.4R3.8;
groups {
    INTERFACE_MPLS {
        interfaces {
            <*> {
                mtu 9000;
            }
        }
    }
}
system {
    host-name PE-TEST;
    login {
        user permanent {
            uid 2001;
        }
        user ancien {
            full-name "Agent Ancien";
            uid 2000;
            class super-user;
            authentication {
                encrypted-password /* SECRET-DATA */; ## SECRET-DATA
            }
        }
    }
    syslog {
        user * {
            any emergency;
        }
    }
}
interfaces {
    xe-0/0/1 {
        unit 2000 {
            enable;
            description "{MINE FICTIVE (MF) |cid=LCD00009390|Gbps=1|loc=SITE|note=DIA}";
            bandwidth 1g;
            family inet {
                policer {
                    input MF-1Gbps;
                    output MF-1Gbps;
                }
                address 192.0.2.113/28;
            }
        }
    }
}
firewall {
    family inet {
        filter RE {
            term FIN {
                then accept;
            }
        }
    }
    policer MF-1Gbps {
        if-exceeding {
            bandwidth-limit 1g;
            burst-size-limit 1m;
        }
        then discard;
    }
}
protocols {
    isis {
        interface et-1/1/0.0 {
            ldp-synchronization;
            level 1 disable;
            level 2 metric 3000;
            point-to-point;
        }
    }
}
"""


def lines(text):
    return mask_config(text.encode()).lines


class Rows:
    base = ""

    def rows(self, *changes):
        old = new = self.base
        for before, after in changes:
            self.assertIn(before, new)
            new = new.replace(before, after)
        return [(r.domain, r.label, r.target, r.before, r.after)
                for r in compare_configurations(lines(old), lines(new))]


class InsightTests(Rows, SimpleTestCase):
    base = BASE

    def test_identical_and_other_vendor(self):
        self.assertEqual(self.rows(), [])
        self.assertEqual(compare_configurations(["hostname a"], ["hostname b"]), [])

    def test_header_after_the_hardware_comments(self):
        self.assertEqual(header_index(lines(BASE)), 6)
        self.assertIsNone(header_index(["version 1;", "## Last commit: x"]))
        self.assertEqual(self.rows(("13:32:19 CAT by agent.un", "14:00:00 CAT by agent.deux")), [
            ("Agents", "Dernier commit de l'équipement", "",
             "agent.un, 21/12/2026 13:32:19 CAT", "agent.deux, 21/12/2026 14:00:00 CAT")])

    def test_capacity(self):
        changes = [("Gbps=1|", "Gbps=1.5|"), ("bandwidth 1g;", "bandwidth 1536000000;"),
                   ("put MF-1Gbps;", "put 1.5Gbps;"),
                   ("    policer MF-1Gbps {", "    policer 1.5Gbps {\n        if-exceeding {\n"
                    "            bandwidth-limit 1536000000;\n            burst-size-limit 1m;\n        }\n"
                    "        then discard;\n    }\n    policer MF-1Gbps {")]
        rows = self.rows(*changes)
        self.assertIn(("Capacités", "Bande passante déclarée", "xe-0/0/1 · 2000", "1 Gbps", "1,536 Gbps"), rows)
        self.assertIn(("Capacités", "Policer appliqué en entrée", "xe-0/0/1 · 2000", "MF-1Gbps", "1.5Gbps"), rows)
        self.assertIn(("Capacités", "Débit du policer", "1.5Gbps", "", "1,536 Gbps"), rows)
        new = BASE
        for before, after in changes:
            new = new.replace(before, after)
        services = [(c.label, c.before, c.after, c.checks) for c in compare_services(lines(BASE), lines(new))]
        self.assertEqual(services, [("Débit vendu modifié", "1 Gbps", "1,5 Gbps", []),
                                    ("Limite modifiée", "1 Gbps", "1,536 Gbps", [])])

    def test_link_metric(self):
        self.assertEqual(self.rows(("metric 3000", "metric 5000")),
                         [("Liaisons", "Métrique IS-IS niveau 2", "et-1/1/0.0", "3000", "5000")])

    def test_account_removed(self):
        start, end = BASE.index("        user ancien"), BASE.index("    }\n    syslog")
        self.assertEqual(self.rows((BASE[start:end], "")),
                         [("Comptes", "Compte local", "ancien", 'full-name "Agent Ancien", class super-user', "")])

    def test_tacacs_and_firewall_rule(self):
        rows = self.rows(
            ("    syslog {", "    tacplus-server {\n        192.0.2.78 {\n            port 49;\n"
             "            secret /* SECRET-DATA */; ## SECRET-DATA\n            source-address 192.0.2.103;\n"
             "        }\n    }\n    syslog {"),
            ("            term FIN {", "            term AAA {\n                from {\n                    protocol tcp;\n"
             "                }\n                then {\n                    policer P-AAA;\n                    accept;\n"
             "                }\n            }\n            term FIN {"))
        self.assertEqual(rows, [
            ("Authentification", "Serveur TACACS+", "192.0.2.78", "", "port 49, source-address 192.0.2.103"),
            ("Filtrage", "Règle", "inet · RE · AAA", "", "from protocol tcp, then policer P-AAA, then accept")])

    def test_hardware(self):
        line = "#       Xcvr 5     REV 01   740-000001   SP0000000005      SFP-LX10\n"
        self.assertEqual(self.rows((line, line + line.replace("Xcvr 5", "Xcvr 6").replace("05 ", "06 "))), [
            ("Matériel", "Module optique", "PIC 0 / Xcvr 6", "", "REV 01 · 740-000001 · SP0000000006 · SFP-LX10")])

    def test_unknown_directives_are_never_silent(self):
        self.assertEqual(self.rows(("any emergency;", "any error;")),
                         [("Autres", "Directives non interprétées", "system › syslog", "1 retirée", "1 ajoutée")])
        self.assertEqual(self.rows(("mtu 9000;", "mtu 9100;"))[0][2], "groups › INTERFACE_MPLS")


CISCO = """! Image: Software: ASR920
!
!
! Last configuration change at 09:16:42 LUSAKA Mon Dec 28 2026 by agent.un
! NVRAM config last updated at 09:17:36 LUSAKA Mon Dec 28 2026 by agent.un
!
version 15.6
no service pad
hostname PE-TEST
!
enable secret 5 $1$abcd$FICTIFfictifFICTIF0000
!
no aaa new-model
clock timezone LUSAKA 2 0
!
spanning-tree mode mst
username ancien privilege 15 secret 5 $1$abce$FICTIFfictifFICTIF0001
username oxidized privilege 15 secret 5 $1$abcf$FICTIFfictifFICTIF0002
!
policy-map P-10M
 class class-default
  police cir 10000000
!
interface GigabitEthernet0/0/3
 description {BANQUE FICTIVE}
 mtu 4800
 no ip address
 no negotiation auto
 no keepalive
 service instance 3620 ethernet
  description {BANQUE FICTIVE |cid=LCD00002000|Mbps=10|loc=SITE|note=L2VPN}
  encapsulation dot1q 3620
  service-policy input P-10M
 !
!
interface GigabitEthernet0/0/4
 description LIEN COEUR
 isis metric 3000 level-2
!
tacacs-server host 192.0.2.78
tacacs-server key 7 0000FICTIF0000
!
line vty 0 4
 access-class 1 in
 exec-timeout 30 0
 password 7 0000FICTIF0001
 login local
 transport input telnet ssh
!
ntp server 192.0.2.40
"""


class CiscoInsightTests(Rows, SimpleTestCase):
    base = CISCO

    def test_negotiation_and_unsaved_change(self):
        self.assertEqual(self.rows(("change at 09:16:42", "change at 10:46:13"),
                                   (" no negotiation auto", " negotiation auto")), [
            ("Agents", "Dernière modification de l'équipement", "",
             "agent.un, 28/12/2026 09:16:42 LUSAKA", "agent.un, 28/12/2026 10:46:13 LUSAKA"),
            ("Agents", "Modification enregistrée en NVRAM", "", "Oui", "Non, perdue en cas de redémarrage"),
            ("Liaisons", "Négociation automatique", "GigabitEthernet0/0/3", "Désactivé", "Activé")])
        self.assertNotIn("Last configuration", "".join(without_header(lines(CISCO))))
        self.assertNotIn("NVRAM", "".join(without_header(lines(CISCO))))

    def test_accounts_never_show_the_hash(self):
        line = "username ancien privilege 15 secret 5 $1$abce$FICTIFfictifFICTIF0001\n"
        rows = self.rows((line, ""))
        self.assertEqual(rows, [("Comptes", "Compte local", "ancien", "privilège 15", "")])
        self.assertNotIn("FICTIFfictif", str(rows) + "".join(lines(CISCO)))
        self.assertNotIn("0000FICTIF", "".join(lines(CISCO)))

    def test_aaa_and_lines(self):
        rows = self.rows(
            ("no aaa new-model\n", "aaa new-model\n!\naaa group server tacacs+ GROUPE\n server name PRINCIPAL\n!\n"
             "aaa authentication login default group tacacs+ local\n"
             "aaa authorization commands 15 default group tacacs+ local\naaa accounting update newinfo\n"
             "aaa session-id common\n"),
            ("tacacs-server key", "ip tacacs source-interface Loopback0\ntacacs server PRINCIPAL\n key 7 0000FICTIF0002\n!\ntacacs-server key"),
            (" exec-timeout 30 0\n", ""), (" login local\n", ""))
        self.assertNotIn("FICTIF0002", str(rows))
        self.assertCountEqual(rows, [
            ("Authentification", "Modèle AAA", "", "Désactivé", "Activé"),
            ("Authentification", "Groupe AAA", "GROUPE", "", "server name PRINCIPAL"),
            ("Authentification", "Règle AAA", "authentication login default", "", "group tacacs+ local"),
            ("Authentification", "Règle AAA", "authorization commands 15 default", "", "group tacacs+ local"),
            ("Authentification", "Règle AAA", "accounting update", "", "newinfo"),
            ("Authentification", "Interface source TACACS", "", "", "Loopback0"),
            ("Authentification", "Serveur TACACS", "PRINCIPAL", "", "Présent"),
            ("Authentification", "Délai d'inactivité", "line vty 0 4", "30 0", ""),
            ("Authentification", "Mode de connexion", "line vty 0 4", "login local", ""),
            ("Autres", "Directives non interprétées", "aaa session-id common", "", "1 ajoutée")])

    def test_capacity_and_metric(self):
        self.assertEqual(self.rows(("cir 10000000", "cir 20000000"), ("metric 3000", "metric 5000")), [
            ("Capacités", "Débit de la politique", "P-10M", "10 Mbps", "20 Mbps"),
            ("Liaisons", "Métrique IS-IS", "GigabitEthernet0/0/4", "3000 level-2", "5000 level-2")])

    def test_others(self):
        self.assertEqual(self.rows(("mode mst", "mode rapid-pvst"), ("ASR920", "ASR903")), [
            ("Autres", "Directives non interprétées", "Commentaires Oxidized", "1 retirée", "1 ajoutée"),
            ("Autres", "Directives non interprétées", "spanning-tree mode mst", "1 retirée", ""),
            ("Autres", "Directives non interprétées", "spanning-tree mode rapid-pvst", "", "1 ajoutée")])

    def test_port_and_instance_are_one_service(self):
        services = read_services(lines(CISCO))
        self.assertEqual([(s.unit, s.reference, s.limit_label) for s in services],
                         [("3620", "LCD00002000", "10 Mbps (entrée seule)")])

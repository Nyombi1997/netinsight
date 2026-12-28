from datetime import timedelta
from io import BytesIO, StringIO
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from audit.models import ChangeAttribution, Operator
from configurations.models import ConfigFile, ConfigVersion, GitCommit
from devices.models import Device, Region, Site
from .engine import movement, run
from .exports import safe
from .models import Binding, Scan, Point
from .parsers import parse
from .stats import summary, stock, totals, impact
from .units import bps, display


def config(rates):
    lines = ["interface Loopback0"]
    for i, rate in rates.items():
        lines.extend([f"interface Gi{i}", " description CLIENT-TEST", f" service-policy input P{i}",
                      f" service-policy output P{i}", f"policy-map P{i}", " class class-default",
                      f"  shape average {rate*1000000}"])
    return lines


class ParserTests(SimpleTestCase):
    def test_units(self):
        for label, n in [("512 Kbps",512000),("1,5 Mbps",1500000),("2.048 Mbps",2048000),
                         ("2.5 Gbps",2500000000),("1 Tbps",10**12),("1 bps",1)]:
            self.assertEqual(bps(label), n)
            self.assertEqual(bps(display(n)), n)
        self.assertIsNone(bps("100"))
        self.assertEqual(display(None),"Non disponible")

    def test_cisco(self):
        ports, _ = parse(["interface Gi1.1"," bandwidth 512"," service-policy output PLAN-100M",
                          "policy-map PLAN-100M"," class class-default","  shape average 200000000"])
        self.assertEqual(ports["Gi1.1"]["tx"],200000000)
        self.assertEqual(ports["Gi1.1"]["administrative"],512000)
        self.assertIn("incohérent",ports["Gi1.1"]["issue"])

    def test_junos(self):
        ports, _ = parse(["set interfaces ge-0/0/1 unit 5 family inet policer input P50",
                          "set firewall policer P50 if-exceeding bandwidth-limit 50m"])
        self.assertEqual(ports["ge-0/0/1.5"]["rx"],50000000)

    def test_vrp(self):
        data = parse(["interface GE1"," qos car inbound cir 50000 pir 200000"])[0]["GE1"]
        self.assertEqual(data["rx_qos"]["cir"],50000000)
        self.assertEqual(data["rx_qos"]["pir"],200000000)

    def test_shared(self):
        for rate in (100,200):
            ports,_ = parse(config({"1":rate})+["interface Gi2"," service-policy input P1"])
            self.assertEqual(ports["Gi2"]["rx"],rate*10**6)

    def test_hierarchy_percent(self):
        for line in ("shape average percent 20","service-policy CHILD"):
            self.assertIsNone(parse(config({"1":10})+["  "+line])[0]["Gi1"]["rx"])

    def test_migration(self):
        self.assertEqual(movement(Point(device_id=1,value=100),Point(device_id=2,value=100)),("Migration",0))

    def test_injection(self):
        for v in ("=1"," +abc","-2","@abc","\t=2"):
            self.assertTrue(safe(v).startswith("'"))

    def test_unrecognised(self):
        self.assertTrue(parse(["unknown"])[1])


class CapacityTests(TestCase):
    def setUp(self):
        self.device = Device.objects.create(netbox_id=1,name="PE1",site=Site.objects.create(name="S1",region=Region.objects.create(name="R1")))
        self.file = ConfigFile.objects.create(path="PE1")
        self.start = timezone.now()-timedelta(days=15)
        self.data = {}
        self.admin = get_user_model().objects.create_user(username="test-cap", is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)
        mock = patch("capacities.engine.read_version",side_effect=lambda v: SimpleNamespace(lines=self.data[v.pk]))
        self.addCleanup(mock.stop)
        self.read = mock.start()

    def bind(self, key, **opts):
        return Binding.objects.create(device=self.device,interface="Gi"+key,service=key,customer=key,
                                      name="Client "+key,reference=opts.pop("reference","sym"),**opts)

    def add(self, lines):
        at = self.start+timedelta(hours=len(self.data))
        c = GitCommit.objects.create(hash=f"{len(self.data):040x}",committed_at=at)
        v = ConfigVersion.objects.create(device=self.device,commit=c,config_file=self.file,committed_at=at,change_type="modified")
        self.data[v.pk] = lines
        return v

    def scenario(self):
        for k in "ABCE":
            self.bind(k)
        self.bind("D",end=self.start+timedelta(hours=1),terminated=True)
        self.add(config(dict(A=100,B=500,D=100,E=200)))
        self.add(config(dict(A=200,B=300,C=1000,E=500)))
        run()

    def test_required(self):
        self.scenario()
        points = Point.objects.all()
        self.assertEqual(summary(stock(points,self.start+timedelta(minutes=10)))["total"],900*10**6)
        sums = totals(points)
        for key,n in zip(("Activation","Augmentation","Diminution","Suppression","Ajouté","Retiré","Variation nette"),
                         (1000,400,200,100,1400,300,1100)):
            self.assertEqual(sums[key],n*10**6)
        self.assertEqual(summary(stock(points,timezone.now()))["total"],2000*10**6)

    def test_incremental(self):
        self.bind("A")
        self.add(config({"A":100}))
        call_command("backfill_capacities","--dry-run",stdout=StringIO())
        self.assertFalse(Scan.objects.exists())
        run()
        self.assertEqual(Point.objects.get().operation,"État initial")
        run()
        self.assertEqual(self.read.call_count,2)
        self.add(config({"A":50}))
        run()
        self.assertEqual(self.read.call_count,3)
        run(rebuild=True)
        self.assertEqual(Point.objects.count(),2)
        self.assertEqual(Binding.objects.count(),1)

    def test_suspension(self):
        self.bind("A")
        c = config({"A":10})
        for lines in (c,c[:2]+[" shutdown"]+c[2:],c,["interface GiA"]):
            self.add(lines)
        run()
        self.assertEqual(list(Point.objects.order_by("at").values_list("operation",flat=True)),
                         ["État initial","Suspension","Réactivation","Limitation supprimée"])

    def test_partial(self):
        self.bind("A")
        self.add(config({"A":100}))
        self.add([])
        run()
        self.assertIsNone(Point.objects.latest("at").delta)

    def test_duplicate(self):
        self.bind("A")
        self.bind("A")
        self.add(config({"A":100}))
        run()
        self.assertIsNone(Point.objects.get().value)

    def test_backup_member(self):
        self.bind("A",reference="backup")
        self.bind("B")
        self.add(config({"A":100,"B":100})+["interface GiB"," channel-group 2 mode active"])
        run()
        self.assertFalse(Point.objects.exclude(value=None).exists())

    def test_asymmetry(self):
        self.bind("A",reference="tx")
        self.add(["interface GiA"," qos car inbound cir 50000"," qos car outbound cir 200000"])
        run()
        p = Point.objects.get()
        self.assertEqual((p.rx,p.tx,p.value),(50000000,200000000,200000000))

    def test_permissions(self):
        self.scenario()
        u = get_user_model().objects.create_user(username="reader-cap")
        self.client.force_login(u)
        self.assertEqual(self.client.get("/capacites/").status_code,403)
        u.user_permissions.add(Permission.objects.get(codename="view_device",content_type__app_label="devices"))
        self.assertNotContains(self.client.get("/capacites/"),"Client A")
        for q in ("format=csv","graph=client","client=A"):
            self.assertEqual(self.client.get("/capacites/?"+q).status_code,403)

    def test_views(self):
        self.scenario()
        self.assertContains(self.client.get("/capacites/?region=R1"),"2 Gbps")
        self.assertNotContains(self.client.get("/capacites/?region=R2"),"2 Gbps")
        for chart in ("stock","net","flows","region","site","agent","client","type","issues"):
            self.assertEqual(self.client.get("/capacites/actualiser/?graph="+chart).status_code,200)

    def test_exports(self):
        self.scenario()
        for fmt in ("csv","xlsx"):
            result = b"".join(self.client.get("/capacites/?format="+fmt+"&client=A").streaming_content)
            if fmt == "xlsx":
                result = ZipFile(BytesIO(result)).read("xl/sheet.xml")
            self.assertIn(b"Client A",result)
            self.assertNotIn(b"Client B",result)
            self.assertNotIn(b"CLIENT-TEST",result)

    def test_agent(self):
        self.scenario()
        v = ConfigVersion.objects.latest("committed_at")
        ChangeAttribution.objects.create(version=v,operator=Operator.objects.create(display_name="NOC"),level="confirmed")
        self.assertEqual(impact(Point.objects.filter(scan__version__attribution__level="confirmed"))["count"],1)

    def test_benchmark(self):
        for i in range(20):
            self.bind(str(i))
        for i in range(300):
            self.add(config({str(j):100+i for j in range(20)}))
        started = perf_counter()
        run()
        elapsed = perf_counter()-started
        self.assertEqual(Point.objects.count(),6000)
        started = perf_counter()
        self.assertEqual(self.client.get("/capacites/").status_code,200)
        print(f"Capacités 300 × 20 : {elapsed:.3f}s ; vue {perf_counter()-started:.3f}s")

    def test_interrupted_read_resumes(self):
        self.bind("A")
        self.add(config({"A":100}))
        self.add(config({"A":200}))
        with patch("capacities.engine.read_version", side_effect=ValueError("test secret")):
            self.assertNotIn("test secret", str(run()))
        self.assertEqual(Scan.objects.count(),0)
        self.assertEqual(run()["versions"],2)

    def test_migration_between_devices(self):
        cut = self.start+timedelta(hours=1)
        self.bind("A", end=cut)
        self.add(config({"A":100}))
        self.device = Device.objects.create(name="PE2",netbox_id=2)
        self.file = ConfigFile.objects.create(path="PE2")
        self.bind("A", start=cut)
        self.add(config({"A":100}))
        run()
        p = Point.objects.latest("at")
        self.assertEqual((p.operation,p.delta),("Migration",0))
        self.assertEqual(summary(stock(Point.objects.all(),timezone.now()))["services"],1)

    def test_unidentified_and_secret(self):
        from .models import Rule
        Rule.objects.create(prefix="CLIENT-", category="Internet")
        self.add(config({"A":50})+["interface GiB"," description CLIENT-secret-FAKE"])
        run()
        self.assertEqual(Point.objects.get().name,"TEST")
        self.assertIsNone(Point.objects.get().value)
        self.assertNotContains(self.client.get("/capacites/"),"FAKE")

    def test_alerts(self):
        from .models import Rule
        Rule.objects.create(prefix="CLIENT-",ticket=True,threshold=10**6,attribution=True)
        self.bind("A")
        for n in (100,200):
            self.add(config({"A":n}))
        run()
        p = Point.objects.latest("at")
        self.assertIn("sans ticket",p.issue)
        self.assertIn("importante",p.issue)
        self.assertIn("incertaine",p.issue)

    def test_temporal(self):
        self.scenario()
        for grain in ("hour","day","week","month","quarter","year"):
            self.assertEqual(self.client.get("/capacites/",{"pas":grain}).status_code,200)
        self.assertEqual(self.client.get("/capacites/?du=err").status_code,400)

    def test_groups(self):
        self.scenario()
        response = self.client.get("/capacites/?graph=region&groupes=1&format=csv")
        data = b"".join(response.streaming_content)
        self.assertIn(b"R1",data)
        self.assertIn(b"2 Gbps",data)

    def test_site_scope(self):
        from accounts.models import UserProfile
        self.scenario()
        reader=get_user_model().objects.create_user(username="restricted")
        reader.user_permissions.add(Permission.objects.get(codename="view_device",content_type__app_label="devices"))
        profile,_ = UserProfile.objects.get_or_create(user=reader)
        profile.allowed_sites.add(Site.objects.create(name="S2"))
        self.client.force_login(reader)
        self.assertNotContains(self.client.get("/capacites/"),"2 Gbps")

    def test_separate_identity_and_export(self):
        self.scenario()
        u=get_user_model().objects.create_user(username="tech")
        for app,code in (("devices","view_device"),("capacities","details")):
            u.user_permissions.add(Permission.objects.get(codename=code,content_type__app_label=app))
        self.client.force_login(u)
        result=self.client.get("/capacites/?col=name")
        self.assertNotContains(result,"Client A")
        self.assertContains(result,"GiA")
        self.assertEqual(self.client.get("/capacites/?format=xlsx").status_code,403)

    def test_poll_no_cookie(self):
        self.assertNotIn("sessionid",self.client.get("/capacites/actualiser/").cookies)

    def test_stock_series(self):
        from .stats import stock_series
        self.scenario()
        spec = stock_series(Point.objects.all(),self.start,self.start+timedelta(hours=3),"hour")
        self.assertEqual(spec["datasets"][0]["data"][-1],2000000000)
        spec = stock_series(Point.objects.all(),self.start+timedelta(days=2),self.start+timedelta(days=4),"day")
        self.assertEqual(spec["datasets"][0]["data"],[2000000000,2000000000])

    def test_missing_policy(self):
        self.bind("A")
        self.add(config({"A":100}))
        self.add(["interface GiA"," service-policy input P-A"])
        run()
        self.assertIsNone(Point.objects.latest("at").value)
        self.assertEqual(totals(Point.objects.all())["Retiré"],0)

    def test_down_before_history(self):
        self.bind("A")
        self.add(["interface GiA"," shutdown"])
        self.add(config({"A":10}))
        run()
        self.assertEqual(Point.objects.latest("at").operation,"Réactivation")

    def test_region_history_and_rebuild(self):
        self.bind("A")
        self.add(config({"A":100}))
        run()
        self.device.site=Site.objects.create(name="S2",region=Region.objects.create(name="R2"))
        self.device.save()
        self.add(config({"A":100}))
        run()
        run(rebuild=True)
        self.assertEqual([p.facts["geography"]["region"] for p in Point.objects.order_by("at")],["R1","R2"])
        for zone,label,n in [("R2","Entrées de périmètre","100 Mbps"),("R1","Sorties de périmètre","-100 Mbps")]:
            response = self.client.get("/capacites/",{"graph":"region","region":zone})
            self.assertEqual(dict(response.context["balance"])[label],n)

    def test_reconciliation(self):
        from .stats import reconcile
        self.bind("A")
        lines=config({"A":100})
        for data in (lines,lines[:2]+[" shutdown"]+lines[2:],lines,["interface GiA"]):
            self.add(data)
        run()
        events=Point.objects.all()
        balance=reconcile({"total":None},{"total":None},events,totals(events))
        self.assertEqual(balance["Réactivations"],10**8)
        self.assertEqual(balance["Ajouts commerciaux hors réactivations"],0)
        self.assertEqual(balance["Suspensions"],-10**8)
        self.assertEqual(balance["Limites perdues ou indéterminées"],-10**8)
        self.assertEqual(balance["Écart de périmètre ou reste à vérifier"],0)

    def test_backup_second_router(self):
        self.bind("A")
        self.add(config({"A":100}))
        self.device=Device.objects.create(netbox_id=5,name="PE5")
        self.file=ConfigFile.objects.create(path="PE5")
        self.bind("A",reference="backup")
        self.add(config({"A":100}))
        run()
        self.assertEqual(summary(stock(Point.objects.all(),timezone.now()))["total"],10**8)

    def test_shared_policy_stock_and_lost_limit(self):
        for key in ("A","B"):
            self.bind(key,reference="tx")
        links = ["interface GiA"," service-policy output P","interface GiB"," service-policy output P"]
        for command in ("shape average 100000000","shape average 200000000","service-policy CHILD"):
            self.add(links + ["policy-map P"," class class-default","  "+command])
        run()
        self.assertEqual(totals(Point.objects.all())["Augmentation"],200000000)
        self.assertEqual(Point.objects.filter(operation="Capacité indéterminée",value=None).count(),2)
        self.assertIsNone(summary(stock(Point.objects.all(),timezone.now()))["total"])

    def test_coverage_and_uncertain(self):
        self.add(config({"A":100}))
        run()
        response=self.client.get("/capacites/")
        self.assertEqual(response.context["uncertain"],"100 Mbps")
        self.assertEqual(response.context["fleet"],{"analysed":1,"total":1})
        self.assertEqual(response.context["excluded"],1)
        self.add(["unknown"])
        run()
        response=self.client.get("/capacites/")
        self.assertEqual(response.context["failed"],1)
        self.assertEqual(response.context["fleet"]["analysed"],0)

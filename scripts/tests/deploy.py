"""Simulations sans réseau, dépôt Git réel ni démon Docker."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
OLD = "a" * 40
NEW = "b" * 40

SSH = r'''
[[ "$*" == *" -O exit "* ]] && exit 0
case "${!#}" in
    "bash -s -- "*) ;;
    *) exit 90 ;;
esac
n=$(($(cat "$D/count")+1))
echo "$n" > "$D/count"
if [[ $n == 2 && $FAULT == early ]]; then
    sed '/^for file in previous_commit/i exit 0' | bash -c "${!#}"
    exit $?
fi
if [[ $n == 3 && $FAULT == truncated ]]; then
    cat >/dev/null
    exit 0
fi
if [[ $n == 3 ]]; then
    case "$FAULT" in
        marker) mv "$B"/*/deployed_ok "$D/missing" ;;
        sha) echo "$OLD" > "$B"/*/deployed_ok ;;
        extra) echo >> "$B"/*/deployed_ok ;;
        head) echo "$OLD" > "$D/head" ;;
        stale) echo old > "$D/active" ;;
    esac
fi
exec bash -c "${!#}"
'''

GIT = r'''
case "$1 $2" in
    "rev-parse --show-toplevel") pwd ;;
    "rev-parse HEAD") if [[ $PWD == "$DEPLOY_PATH" ]]; then cat "$D/head"; else echo "$NEW"; fi ;;
    "rev-parse refs/tags/"*) cat "$D/tag" ;;
    "rev-parse --verify"|"rev-parse refs/deploy/incoming") echo "$NEW" ;;
    "symbolic-ref "*) echo main ;;
    "ls-files "*) exit 1 ;;
    "describe "*) echo fixture ;;
    "push "*) echo transfer >> "$D/writes" ;;
    "tag "*) echo "$3" > "$D/tag" ;;
    "merge "*) echo "$NEW" > "$D/head" ;;
    "rev-parse --is-inside-work-tree"|"status "*|"cat-file "*|"ls-tree "*|"merge-base "*|"diff "*|"log "*|"update-ref "*) ;;
    *) exit 91 ;;
esac
'''

DOCKER = r'''
case "$*" in
    "ps "*)
        for s in config-reader sync; do if [[ -f "$D/$s" ]]; then echo "$s"; fi; done ;;
    "exec config-portal-sync python -c"*) echo "${WORKER_ENABLED:-false}" ;;
    "exec config-portal-sync python manage.py migrate --check") true ;;
    "compose --profile "*" up "*)
        s="${!#}"
        if [[ "$s" == sync ]]; then [[ "$SYNC_ENABLED" == "${WORKER_ENABLED:-false}" ]] || exit 80; fi
        echo "$s" >> "$D/optional_updates"
        cp "$D/local" "$D/$s" ;;
    "inspect -f {{.State.Health.Status}} config-portal-reader") echo healthy ;;
    "inspect -f {{.Image}} config-portal-reader") cat "$D/config-reader" ;;
    "inspect -f {{.Image}} config-portal-sync")
        if [[ "$FAULT" == oldsync && $(cat "$D/count") == 3 ]]; then echo old; else cat "$D/sync"; fi ;;
    *pg_dump*)
        cat >/dev/null
        if [[ $FAULT == mode ]]; then chmod 644 "$B"/*/env.backup; fi
        if [[ $FAULT == noenv ]]; then mv "$B"/*/env.backup "$D/missing"; fi
        if [[ $FAULT == absent ]]; then mv "$B"/*/config_portal.dump "$D/missing"; fi
        if [[ $FAULT != empty ]]; then echo archive; fi ;;
    *pg_restore*) [[ $(cat) == archive && $FAULT != corrupt ]] ;;
    *"web python -") grep -q "/health/ready/" ;;
    *"inspect -f {{.Image}}"*) cat "$D/active" ;;
    "inspect "*Health*)
        if [[ $4 == config-portal-db && $3 != *"Status}} "* ]]; then echo healthy
        elif [[ $FAULT == health || ( $FAULT == db && $4 == config-portal-db && $(cat "$D/count") == 3 ) ]]; then echo 'running unhealthy'
        else echo 'running healthy'; fi ;;
    "inspect "*) echo running ;;
    "image inspect config-portal-web:predeploy-"*) exit 1 ;;
    "image inspect old") [[ $FAULT != image ]] ;;
    "image tag "*) echo "$3" > "$D/saved"; if [[ $FAULT == badtag ]]; then echo wrong > "$D/saved"; fi ;;
    "image inspect -f "*predeploy*) cat "$D/saved" ;;
    "image inspect -f "*) cat "$D/local" ;;
    "compose build web") [[ $FAULT != build ]] || exit 42; echo new > "$D/local" ;;
    "compose up "*) cp "$D/local" "$D/active" ;;
    *"migrate --noinput") [[ $FAULT != migrate ]] || exit 43; echo migrated > "$D/schema" ;;
    *"exec -T web python manage.py migrate --check") [[ $FAULT != pending || $(cat "$D/count") != 3 ]] ;;
    "compose run "*"python -u -c"*)
        [[ "$FAULT" != busy ]] || exit 3
        echo locked
        while read -r command; do
            [[ "$command" == exit ]] && break
            echo locked
        done ;;
    "compose run "*) cat >/dev/null ;;
    "compose version"|info|"ps "*|*"config --quiet"|*pg_isready*) ;;
    *) exit 92 ;;
esac
'''

CURL = r'''
if [[ $(cat "$D/count") == 3 && ${!#} == "http://fixture$FAULT" ]]; then echo 503
elif [[ ${!#} == http://fixture/ ]]; then echo 302
else echo 200; fi
'''


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = d = Path(tmp.name)
        self.b = d / "backups"
        remote = d / "remote"
        remote.mkdir()
        (remote / ".env").write_text("sentinel")
        (remote / "docker-compose.yml").write_text("name: config-portal\n")
        (d / "scripts/lib").mkdir(parents=True)
        for name in ("deploy.sh", "lib/release.sh"):
            shutil.copy(SCRIPTS / name, d / "scripts" / name)
        for name, body in dict(ssh=SSH, git=GIT, docker=DOCKER, curl=CURL,
                               df="printf 'disk\\nx x x 9000\\n'").items():
            exe = d / name
            exe.write_text("#!/bin/bash\nset -e\n" + body)
            exe.chmod(0o700)
        for name, value in dict(head=OLD, active="old", local="unrelated").items():
            (d / name).write_text(value + "\n")
        self.env = dict(PATH=f"{d}:/usr/bin:/bin", D=str(d), B=str(self.b), OLD=OLD,
                        NEW=NEW, DEPLOY_SSH=str(d / "ssh"), DEPLOY_HOST="fixture.invalid",
                        DEPLOY_USER=subprocess.check_output(["whoami"], text=True).strip(),
                        DEPLOY_APP_URL="http://fixture", DEPLOY_BACKUP_ROOT=str(self.b),
                        DEPLOY_PATH=str(remote))

    def deploy(self, fault="", *args, success=False):
        (self.d / "count").write_text("0")
        result = subprocess.run(["bash", "scripts/deploy.sh", "--skip-tests", "--yes", *args],
                                env=dict(self.env, FAULT=fault), cwd=self.d, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15)
        self.assertEqual(result.returncode == 0, success, result.stdout)
        self.assertNotIn("sentinel", result.stdout)
        if not success:
            self.assertNotIn("[10/10]", result.stdout)
            self.assertNotIn("déployé sur", result.stdout)
            self.assertIn("code ", result.stdout)
        return result.stdout

    def test_stdin(self):
        script = "cat >/dev/null\necho fin\n"
        for body, expected in [(script, ""), ("{\n"+script+"} </dev/null\n", "fin\n")]:
            self.assertEqual(subprocess.check_output(["bash", "-s"], input=body, text=True), expected)

    def test_dry_run(self):
        self.deploy("", "--dry-run", success=True)
        self.assertFalse(self.b.exists())
        for name in ("writes", "tag", "saved", "schema"):
            self.assertFalse((self.d / name).exists())
        self.assertEqual((self.d / "head").read_text().strip(), OLD)

    def test_optional(self):
        for service in ("sync", "config-reader"):
            (self.d / service).write_text("old\n")
        log = self.deploy("", "--dry-run", success=True)
        self.assertIn("config-reader,sync", log)
        self.assertFalse((self.d/"optional_updates").exists())
        self.deploy(success=True)
        self.assertEqual((self.d/"optional_updates").read_text().splitlines(), ["config-reader", "sync"])
        rp, = self.b.iterdir()
        self.assertEqual((rp/"sync_enabled").read_text().strip(), "false")
        for service in ("sync","config-reader"):
            self.assertTrue((rp/f"previous_image_{service}").exists())

    def test_reader_alone(self):
        (self.d/"config-reader").write_text("old\n")
        self.deploy(success=True)
        self.assertEqual((self.d/"optional_updates").read_text().splitlines(), ["config-reader"])
        self.assertFalse((self.d/"sync").exists())

    def test_active_worker(self):
        self.env["WORKER_ENABLED"] = "true"
        (self.d/"sync").write_text("old\n")
        self.deploy(success=True)
        rp, = self.b.iterdir()
        self.assertEqual((rp/"sync_enabled").read_text().strip(), "true")
        self.assertEqual((self.d/"optional_updates").read_text().splitlines(), ["sync"])

    def test_busy_worker(self):
        (self.d/"sync").write_text("old\n")
        self.deploy("busy")
        self.assertFalse((self.d/"schema").exists())
        self.assertFalse((self.d/"optional_updates").exists())

    def test_only_sync_independent_check(self):
        (self.d/"sync").write_text("old\n")
        self.deploy("oldsync")
        self.assertEqual((self.d/"optional_updates").read_text().splitlines(), ["sync"])

    def test_partial(self):
        self.assertIn("code 42", self.deploy("build"))
        self.assertIn("--resume", self.deploy())
        self.deploy("", "--resume", "--dry-run", success=True)
        self.assertIn("[10/10]", self.deploy("", "--resume", success=True))
        self.assertEqual(len(list(self.b.iterdir())), 2)
        self.assertIn("existant confirmé", self.deploy(success=True))

    def test_complete_and_rollback(self):
        log = self.deploy(success=True)
        for i in range(1, 11):
            self.assertIn(f"[{i}/10]", log)
        rp, = self.b.iterdir()
        self.assertEqual((rp / "deployed_ok").read_text(), NEW + "\n")
        self.assertEqual((self.d / "saved").read_text().strip(), "old")
        self.assertEqual((self.d / "active").read_text().strip(), "new")
        self.assertTrue((self.d / "schema").exists())
        # Retour manuel simulé sur un schéma compatible, en conservant le point.
        for source, dest in [("tag", "head"), ("saved", "active")]:
            shutil.copy(self.d / source, self.d / dest)
        self.assertEqual((self.d / "head").read_text(), (rp / "previous_commit").read_text())
        self.assertEqual((self.d / "active").read_text().strip(), "old")
        self.assertEqual((rp / "config_portal.dump").read_text(), "archive\n")


def failure(fault, stage):
    def test(self):
        log = self.deploy(fault)
        self.assertIn(f"[{stage}/10]", log)
        if stage == 6:
            self.assertIn("Migrations (code 43)", log)
        if stage == 2:
            self.assertEqual((self.d / "head").read_text().strip(), OLD)
        if fault == "early":
            self.assertEqual(next(self.b.glob("*/config_portal.dump")).read_text(), "archive\n")
            self.assertIn("Marqueur deployed_ok absent", log)
        if stage == 9:
            self.assertEqual((self.d / "count").read_text().strip(), "3")
    return test


for stage, faults in {
    2: "absent empty corrupt image mode noenv badtag", 4: "build", 6: "migrate", 8: "health",
    9: "early truncated marker sha extra head stale db pending /connexion/ / /health/live/ /health/ready/",
}.items():
    for fault in faults.split():
        setattr(Deployment, "test_" + fault.replace("/", "_"), failure(fault, stage))

if __name__ == "__main__":
    unittest.main()

import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "next-version.py"


class NextVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = pathlib.Path(self.temp.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        (self.repo / "VERSION").write_text("0.3.0\n")
        self.git("add", "VERSION")
        self.commit("chore: initial")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, text=True,
                              capture_output=True, check=True).stdout.strip()

    def commit(self, message):
        self.git("commit", "--allow-empty", "-m", message)

    def version(self):
        return subprocess.run(["python3", str(SCRIPT)], cwd=self.repo, text=True,
                              capture_output=True, check=True).stdout.strip()

    def test_release_rules(self):
        self.git("tag", "v0.3.0")
        self.commit("docs: update readme")
        self.commit("chore(homebrew): bump cask to 0.3.0")
        self.assertEqual(self.version(), "")
        self.commit("fix(updates): repair download")
        self.assertEqual(self.version(), "0.3.1")
        self.commit("Merge pull request #12\n\nfeat: add a launcher action")
        self.assertEqual(self.version(), "0.4.0")
        self.commit("refactor!: change settings")
        self.assertEqual(self.version(), "0.4.0")

    def test_breaking_after_one(self):
        self.git("tag", "v1.2.3")
        self.commit("fix: change behavior\n\nBREAKING CHANGE: remove old option")
        self.assertEqual(self.version(), "2.0.0")

    def test_prerelease_tags_do_not_affect_stable_version(self):
        self.git("tag", "v0.3.0")
        self.commit("feat: new action")
        self.git("tag", "v1.0.0-beta.1")
        self.assertEqual(self.version(), "")
        self.commit("fix: polish action")
        self.assertEqual(self.version(), "0.4.0")

    def test_no_tag_uses_version_file(self):
        self.commit("perf: speed up search")
        self.assertEqual(self.version(), "0.3.1")

    def test_manual_release_requires_atomic_push(self):
        root = self.repo
        scripts = root / "scripts"
        scripts.mkdir()
        shutil.copy(SCRIPT.with_name("release.sh"), scripts)
        self.git("add", "scripts")
        self.commit("chore: install release script")
        self.git("tag", "v0.3.0")
        self.commit("feat: pending feature")
        before = self.git("rev-parse", "HEAD")
        self.assertEqual(self.version(), "0.4.0")

        with tempfile.TemporaryDirectory() as directory:
            remote = pathlib.Path(directory) / "origin.git"
            self.git("init", "--bare", str(remote))
            self.git("remote", "add", "origin", str(remote))
            self.git("push", "origin", "main", "--tags")
            # Stub only the Swift suite. Exercise real Git against a local remote.
            swift = pathlib.Path(directory) / "swift"
            swift.write_text('#!/bin/sh\n[ "$1" = test ]\n')
            swift.chmod(0o755)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"],
                       GIT_ALLOW_PROTOCOL="file")
            def release(*args):
                return subprocess.run(["bash", "scripts/release.sh", *args], cwd=root,
                                      env=env, text=True, capture_output=True)

            self.git("--git-dir", str(remote), "config", "receive.advertiseAtomic", "false")
            rejected = release("0.3.1", "--yes")
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("atomic", rejected.stderr.lower())
            self.assertEqual(self.git("ls-remote", "origin", "refs/heads/main").split()[0], before)
            self.assertEqual(self.git("ls-remote", "origin", "refs/tags/v0.3.1"), "")

            self.git("--git-dir", str(remote), "config", "receive.advertiseAtomic", "true")
            self.git("tag", "-d", "v0.3.1")
            self.git("checkout", "-B", "main", before)
            result = release("0.3.1", "--yes")
            self.assertEqual(result.returncode, 0, result.stderr)
            head = self.git("rev-parse", "HEAD")
            for ref in ("refs/heads/main", "refs/tags/v0.3.1^{}"):
                self.assertEqual(self.git("--git-dir", str(remote), "rev-parse", ref), head)
            self.assertEqual(self.version(), "")
            deferred = release("0.3.2", "--no-push")
            self.assertEqual(deferred.returncode, 0, deferred.stderr)
            self.assertIn("git push --atomic origin main refs/tags/v0.3.2", deferred.stdout)
            self.assertEqual(self.git("ls-remote", "origin", "refs/tags/v0.3.2"), "")

    def test_older_main_push_after_newer_tag(self):
        self.git("tag", "v0.3.0")
        self.commit("fix: first")
        older = self.git("rev-parse", "HEAD")
        self.commit("feat: second")
        self.git("tag", "v0.4.0")
        self.git("checkout", "--detach", older)
        self.assertEqual(self.version(), "")


if __name__ == "__main__":
    unittest.main()

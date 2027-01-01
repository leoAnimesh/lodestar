import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest


SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
ORDER = SCRIPTS / "release_order.py"
WORKFLOW = SCRIPTS.parent / ".github/workflows/release.yml"


class ReleaseOrderTests(unittest.TestCase):
    def workflow_step(self, job, step):
        ruby = (
            'require "yaml"; '
            'workflow = YAML.load_file(ARGV[0]); '
            'step = workflow.fetch("jobs").fetch(ARGV[1]).fetch("steps")'
            '.find { |s| s["name"] == ARGV[2] }; '
            'abort "step not found" unless step; print step.fetch("run")'
        )
        return subprocess.run(
            ["ruby", "-e", ruby, str(WORKFLOW), job, step],
            text=True, capture_output=True, check=True
        ).stdout

    def publish(self, version, tags):
        return subprocess.run(
            ["python3", str(ORDER), "publish", version], input=tags,
            text=True, capture_output=True, check=True
        ).stdout.strip()

    def test_older_build_finishing_later_is_skipped(self):
        published = "v0.9.9\nv0.10.0\n"
        self.assertEqual(self.publish("0.9.10", published), "false")
        self.assertEqual(self.publish("0.10.0", published), "true")
        self.assertEqual(self.publish("0.10.1", published), "true")

    def test_prerelease_tags_do_not_block_stable(self):
        self.assertEqual(self.publish("0.10.0", "v1.0.0-beta.1\nv0.9.9\n"), "true")

    def test_cask_cannot_move_backward(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "Casks").mkdir()
            cask = root / "Casks/lodestar.rb"
            original = '  version "0.10.0"\n  sha256 "' + "a" * 64 + '"\n'
            cask.write_text(original)
            sums = root / "SHA256SUMS.txt"
            sums.write_text("b" * 64 + "  Lodestar-0.9.10.dmg\n")
            result = subprocess.run(
                ["bash", str(SCRIPTS / "bump-homebrew.sh"), "0.9.10", str(sums), str(root)],
                text=True, capture_output=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("backward", result.stderr)
            self.assertEqual(cask.read_text(), original)
            sums.write_text("b" * 64 + "  Lodestar-0.10.1.dmg\n")
            subprocess.run(
                ["bash", str(SCRIPTS / "bump-homebrew.sh"), "0.10.1", str(sums), str(root)],
                text=True, capture_output=True, check=True
            )
            self.assertIn('version "0.10.1"', cask.read_text())

    def test_malformed_cask_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            cask = pathlib.Path(directory) / "lodestar.rb"
            cask.write_text('  version "latest"\n')
            result = subprocess.run(
                ["python3", str(ORDER), "cask", "1.0.0", str(cask)], capture_output=True
            )
            self.assertNotEqual(result.returncode, 0)

    def test_publish_step_skips_an_older_build(self):
        step = self.workflow_step("release", "Publish GitHub release")
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / ".release-tools/scripts").mkdir(parents=True)
            shutil.copy(ORDER, root / ".release-tools/scripts/release_order.py")
            gh = root / "gh"
            gh.write_text(
                '#!/bin/sh\n'
                'if [ "$1" = api ]; then printf "%s\\n" "$PUBLISHED_TAGS"; exit 0; fi\n'
                'echo "$*" >> "$CALL_LOG"\n'
                'if [ "$1 $2" = "release view" ]; then exit 1; fi\n'
            )
            gh.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"],
                       GITHUB_REPOSITORY="example/lodestar", GITHUB_OUTPUT=str(root / "output"),
                       CALL_LOG=str(root / "calls"), PUBLISHED_TAGS="v0.10.0", PRERELEASE="false")
            def run(version):
                subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step],
                               cwd=root, env=dict(env, VERSION=version), check=True,
                               capture_output=True, text=True)
            run("0.9.10")
            self.assertEqual((root / "output").read_text(), "published=false\n")
            self.assertFalse((root / "calls").exists())
            run("0.10.1")
            self.assertIn("release create v0.10.1", (root / "calls").read_text())
            self.assertIn("published=true", (root / "output").read_text())

    def test_automatic_publish_tags_the_built_commit(self):
        step = self.workflow_step("release", "Publish GitHub release")
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            repo = root / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.run(["git", *args], cwd=repo, text=True,
                                      capture_output=True, check=True).stdout.strip()
            git("init", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            git("commit", "--allow-empty", "-m", "feat: test")
            sha = git("rev-parse", "HEAD")
            git("init", "--bare", str(root / "remote.git"))
            git("remote", "add", "origin", str(root / "remote.git"))
            (repo / ".release-tools/scripts").mkdir(parents=True)
            shutil.copy(ORDER, repo / ".release-tools/scripts/release_order.py")
            gh = root / "gh"
            gh.write_text('#!/bin/sh\nif [ "$1" = api ]; then exit 0; fi\n'
                          'echo "$*" >> "$CALL_LOG"\n'
                          'if [ "$1 $2" = "release view" ]; then exit 1; fi\n')
            gh.chmod(0o755)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"],
                       GITHUB_REPOSITORY="example/lodestar", GITHUB_OUTPUT=str(root / "output"),
                       GITHUB_SHA=sha, CALL_LOG=str(root / "calls"), VERSION="0.4.0",
                       PRERELEASE="false", AUTO="true", RUNNER_TEMP=str(root))
            subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step],
                           cwd=repo, env=env, text=True, capture_output=True, check=True)
            self.assertEqual(git("rev-parse", "v0.4.0^{commit}"), sha)
            self.assertIn("refs/tags/v0.4.0", git("ls-remote", "--tags", "origin"))
            self.assertIn("release create v0.4.0", (root / "calls").read_text())


if __name__ == "__main__":
    unittest.main()

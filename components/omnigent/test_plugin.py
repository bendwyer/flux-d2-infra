"""Run by test.sh inside the server image, with the deployed settings in CONFIG."""

import copy
import os
import unittest
from pathlib import Path

import yaml
from omnigent.onboarding.sandboxes.profiles import (
    ProviderSandboxProfile,
    SandboxProfileAccessDenied,
    SandboxProfileChanged,
    SandboxProfileContext,
)
from omnigent.onboarding.sandboxes.types import SandboxConfigError
from omnigent.server.managed_hosts import parse_sandbox_config
from omnigent.spec import load

NAME = "openshell_home"
PERSON = SandboxProfileContext(user_id="someone@example.com", workspace_id=1)
MACHINE = SandboxProfileContext(user_id=os.environ["OMNIGENT_MACHINE_SUB"], workspace_id=1)


class Plugin(unittest.TestCase):
    def setUp(self):
        self.sandbox = yaml.safe_load(os.environ["CONFIG"])["sandbox"]
        self.profiles = self.sandbox[NAME]["profiles"]

    def launcher(self):
        # Omnigent's own parser, so this fails if it no longer finds or accepts the plugin.
        return parse_sandbox_config(self.sandbox).for_provider(NAME).launcher_factory()

    def test_people_see_every_profile(self):
        seen = {profile.id for profile in self.launcher().list_profiles(PERSON)}
        self.assertEqual(seen, {profile["id"] for profile in self.profiles})

    def test_choosing_a_profile_sets_its_credentials(self):
        for wanted in self.profiles:
            launcher = self.launcher()
            (profile,) = [p for p in launcher.list_profiles(PERSON) if p.id == wanted["id"]]
            launcher.select_profile(PERSON, profile)
            self.assertEqual(launcher._providers, tuple(wanted["providers"]))

    def test_jobs_only_get_profiles_marked_for_them(self):
        private = {"id": "private", "name": "Private", "providers": ["secret"]}
        self.profiles.append(private)
        launcher = self.launcher()
        (profile,) = [p for p in launcher.list_profiles(PERSON) if p.id == "private"]
        self.assertNotIn("private", {p.id for p in launcher.list_profiles(MACHINE)})
        with self.assertRaises(SandboxProfileAccessDenied):
            launcher.select_profile(MACHINE, profile)

    def test_a_changed_or_unknown_profile_is_refused(self):
        launcher = self.launcher()
        profile = launcher.list_profiles(PERSON)[0]
        other = {"name": "x", "description": "", "revision": "x"}
        with self.assertRaises(SandboxProfileChanged):
            launcher.select_profile(PERSON, ProviderSandboxProfile(id=profile.id, **other))
        with self.assertRaises(SandboxProfileAccessDenied):
            launcher.select_profile(PERSON, ProviderSandboxProfile(id="missing", **other))

    def test_nothing_starts_without_a_profile(self):
        with self.assertRaises(SandboxConfigError):
            self.launcher().provision("x")

    def test_bad_settings_are_refused(self):
        good = copy.deepcopy(self.sandbox)
        for name, change in {
            "misspelled": {"automated": True},
            "no credentials": {"providers": []},
            "duplicate": {"id": self.profiles[1]["id"]},
        }.items():
            with self.subTest(name):
                self.sandbox = copy.deepcopy(good)
                self.sandbox[NAME]["profiles"][0].update(change)
                with self.assertRaises(ValueError):
                    self.launcher()


class Reviews(unittest.TestCase):
    """What the agent-review image relies on."""

    def test_its_profiles_exist_and_hold_no_github_credential(self):
        profiles = yaml.safe_load(os.environ["CONFIG"])["sandbox"][NAME]["profiles"]
        providers = {p["id"]: p["providers"] for p in profiles if p.get("automation")}
        common = ["claude-subscription", "claude-telemetry"]
        self.assertEqual(providers["no-github"], common)
        self.assertEqual(providers["public-repos"], [*common, "github-checkout"])

    def test_its_agents_load_with_their_tool_limits(self):
        read_only = ["Read", "Grep", "Glob"]
        agents = {
            "correctness-review": read_only,
            "security-review": read_only,
            "intent-review": read_only,
            "challenge-review": read_only,
            "outside-pr-review": [],
        }
        # Omnigent only logs a path it cannot load, so a wrong one would go unnoticed.
        paths = {path.stem: path for path in map(Path, os.environ["AGENTS"].replace(" ", "").split(":"))}
        self.assertEqual(set(paths), set(agents))
        for name, tools in agents.items():
            with self.subTest(name):
                path = paths[name]
                agent = load(path)
                self.assertEqual(agent.name, name)
                self.assertIn(agent.executor.model, ("opus", "sonnet"))
                (policy,) = yaml.safe_load(path.read_text())["policies"].values()
                self.assertTrue(policy["handler"].endswith(".allow_only_tools"))
                self.assertEqual(policy["factory_params"], {"tools": tools})


if __name__ == "__main__":
    unittest.main()

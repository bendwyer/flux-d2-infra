"""OpenShell sandboxes for Omnigent, with a choice of credentials for each session."""

import hashlib
import json
from typing import ClassVar

from omnigent.onboarding.sandboxes.openshell import OpenShellSandboxLauncher
from omnigent.onboarding.sandboxes.profiles import (
    PROFILE_ID_PATTERN,
    ProviderSandboxProfile,
    SandboxProfileAccessDenied,
    SandboxProfileChanged,
    SandboxProfileContext,
)
from omnigent.onboarding.sandboxes.registry import (
    SandboxProviderContribution,
    SandboxProviderMetadata,
)
from omnigent.onboarding.sandboxes.types import SandboxConfigError
from omnigent.server.routes.client_credentials import configured_machine_sub
from pydantic import BaseModel, ConfigDict, Field, field_validator

NAME = "openshell_profiles"
# Same lifetime as Omnigent's own OpenShell sandboxes.
TOKEN_TTL_S = 7 * 24 * 3600


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=PROFILE_ID_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    # The OpenShell providers, which decide the credentials and the reachable addresses.
    providers: list[str] = Field(min_length=1)
    # Whether unattended jobs may use it. Off unless a profile says so.
    automation: bool = False

    def public(self) -> ProviderSandboxProfile:
        # Covers only the access, so a new image does not lock people out of older sessions.
        access = json.dumps(sorted(self.providers)).encode()
        return ProviderSandboxProfile(
            id=self.id,
            name=self.name,
            description=self.description,
            revision=hashlib.sha256(access).hexdigest(),
        )


class Config(BaseModel):
    """The settings of Omnigent's own `sandbox.openshell` block, with profiles."""

    model_config = ConfigDict(extra="forbid")

    image: str = Field(min_length=1)
    cluster: str = Field(min_length=1)
    env: list[str] = []
    workspace: str | None = None
    node_selector: dict[str, str] | None = None
    runtime_class: str | None = None
    profiles: list[Profile] = Field(min_length=1)

    @field_validator("profiles")
    @classmethod
    def unique(cls, profiles: list[Profile]) -> list[Profile]:
        if len({profile.id for profile in profiles}) != len(profiles):
            raise ValueError("profile ids must be unique")
        return profiles


class ProfileLauncher(OpenShellSandboxLauncher):
    provider: ClassVar[str] = NAME
    manages_profiles: ClassVar[bool] = True

    def __init__(self, *, config: Config) -> None:
        super().__init__(**config.model_dump(exclude={"profiles"}))
        self._profiles = {profile.id: profile for profile in config.profiles}

    def list_profiles(self, context: SandboxProfileContext) -> list[ProviderSandboxProfile]:
        return [p.public() for p in self._profiles.values() if self._allowed(p, context)]

    @staticmethod
    def _allowed(profile: Profile, context: SandboxProfileContext) -> bool:
        return profile.automation or context.user_id != configured_machine_sub()

    def select_profile(
        self, context: SandboxProfileContext, profile: ProviderSandboxProfile
    ) -> None:
        chosen = self._profiles.get(profile.id)
        if chosen is None or not self._allowed(chosen, context):
            raise SandboxProfileAccessDenied("This sandbox profile is not available")
        if chosen.public().revision != profile.revision:
            raise SandboxProfileChanged("This sandbox profile's access has changed")
        self.close()
        self._providers = tuple(chosen.providers)

    def provision(self, name: str) -> str:
        if not self._providers:
            raise SandboxConfigError("No sandbox profile was selected")
        return super().provision(name)


def contribution() -> SandboxProviderContribution:
    return SandboxProviderContribution(
        name="openshell-profiles",
        providers={
            NAME: SandboxProviderMetadata(
                name=NAME,
                launcher_class=f"{__name__}:{ProfileLauncher.__name__}",
                config_model=Config,
                managed_token_ttl_s=TOKEN_TTL_S,
                manages_profiles=True,
            )
        },
    )

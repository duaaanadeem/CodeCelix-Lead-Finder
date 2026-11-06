"""Provider registry. OWNER: Huzaifa.

The registry never encodes the supported country/niche matrix. In production the
matrix lives in the ``country_niches`` table and is supplied through the
injected ``resolver`` callback (wired up in a later stage). The fallback path
only consults each provider's advertised capabilities and is intended for
standalone tests.

A provider is instantiated lazily through its factory so API credentials and
HTTP clients are only created when a provider is actually selected.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .base import DiscoveryProvider

ProviderFactory = Callable[[], DiscoveryProvider]
ProviderResolver = Callable[[str, str], Sequence[str]]


class ProviderRegistrationError(ValueError):
    """Raised for invalid registry entries."""


class UnknownProviderError(LookupError):
    """Raised when no provider can serve a country/niche pair."""


@dataclass(frozen=True)
class ProviderRegistration:
    """Static registry entry.

    Empty ``countries`` / ``niches`` mean "advertises no restriction"; it does
    not mean the pair is valid. Production validity always comes from the
    database-backed resolver.
    """

    name: str
    factory: ProviderFactory
    countries: frozenset[str] = frozenset()
    niches: frozenset[str] = frozenset()

    def matches(self, country: str, niche: str) -> bool:
        country_code = country.upper()
        niche_code = niche.upper()

        countries_ok = not self.countries or country_code in self.countries
        niches_ok = not self.niches or niche_code in self.niches
        return countries_ok and niches_ok


class ProviderRegistry:
    """Maps ``(country, niche)`` to provider adapters without hardcoding the matrix."""

    def __init__(self, *, resolver: ProviderResolver | None = None) -> None:
        self._registrations: dict[str, ProviderRegistration] = {}
        self._resolver = resolver

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._registrations)

    def register(self, registration: ProviderRegistration) -> None:
        if not registration.name or not registration.name.strip():
            raise ProviderRegistrationError("provider name must not be empty")
        if registration.name in self._registrations:
            raise ProviderRegistrationError(
                f"provider {registration.name!r} is already registered"
            )
        self._registrations[registration.name] = registration

    def register_provider(
        self,
        name: str,
        factory: ProviderFactory,
        *,
        countries: Sequence[str] = (),
        niches: Sequence[str] = (),
    ) -> None:
        self.register(
            ProviderRegistration(
                name=name,
                factory=factory,
                countries=frozenset(country.upper() for country in countries),
                niches=frozenset(niche.upper() for niche in niches),
            )
        )

    def create(self, name: str) -> DiscoveryProvider:
        try:
            registration = self._registrations[name]
        except KeyError as exc:
            raise UnknownProviderError(f"unknown discovery provider {name!r}") from exc

        provider = registration.factory()
        if not isinstance(provider, DiscoveryProvider):
            raise ProviderRegistrationError(
                f"factory for {name!r} did not return a DiscoveryProvider"
            )
        return provider

    def resolve(self, country: str, niche: str) -> DiscoveryProvider:
        """Return the first provider for the pair."""

        providers = self.resolve_all(country, niche)
        if not providers:
            raise UnknownProviderError(
                f"no discovery provider available for country={country!r} niche={niche!r}"
            )
        return providers[0]

    def resolve_all(self, country: str, niche: str) -> list[DiscoveryProvider]:
        """Return all providers that should run for the pair, in priority order."""

        if self._resolver is not None:
            names = list(self._resolver(country, niche))
        else:
            names = [
                registration.name
                for registration in self._registrations.values()
                if registration.matches(country, niche)
            ]

        providers: list[DiscoveryProvider] = []
        for name in names:
            if name not in self._registrations:
                continue
            providers.append(self.create(name))
        return providers

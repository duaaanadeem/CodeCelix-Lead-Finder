"""Discovery provider abstraction. OWNER: Huzaifa.

Every provider adapter returns the same :class:`~app.modules.discovery.schemas.ProviderPage`
of normalized :class:`~app.modules.discovery.schemas.Candidate` objects. Provider
specific raw responses must never leak through this interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..schemas import DiscoveryQuery, ProviderPage


class ProviderError(Exception):
    """Base class for discovery provider failures.

    ``retryable`` is consumed by ``resilience.retry_async``. Error messages must
    never contain API keys or full request headers.
    """

    retryable: bool = False

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        if retryable is not None:
            self.retryable = retryable


class ProviderAuthError(ProviderError):
    retryable = False


class ProviderInvalidRequestError(ProviderError):
    retryable = False


class ProviderResponseError(ProviderError):
    retryable = False


class ProviderRateLimitError(ProviderError):
    retryable = True

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, provider=provider, status_code=status_code, retryable=True)
        self.retry_after = retry_after


class ProviderTimeoutError(ProviderError):
    retryable = True


class ProviderTransientError(ProviderError):
    retryable = True


@dataclass(frozen=True)
class ProviderMetadata:
    """Static provider description used by the registry and diagnostics."""

    name: str
    display_name: str
    supported_countries: frozenset[str] = field(default_factory=frozenset)
    supported_niches: frozenset[str] = field(default_factory=frozenset)
    requires_api_key: bool = True

    def supports(self, country: str, niche: str) -> bool:
        country_code = country.upper()
        niche_code = niche.upper()

        countries_ok = not self.supported_countries or country_code in self.supported_countries
        niches_ok = not self.supported_niches or niche_code in self.supported_niches
        return countries_ok and niches_ok


class DiscoveryProvider(ABC):
    """Common interface implemented by every discovery provider adapter."""

    metadata: ProviderMetadata

    @abstractmethod
    async def search(self, query: DiscoveryQuery) -> ProviderPage:
        """Execute a single search page and return normalized candidates."""

    async def search_all(self, query: DiscoveryQuery) -> ProviderPage:
        """Execute a search, following pagination when the provider supports it.

        The default implementation performs a single page. Providers that expose
        pagination should override this method.
        """

        return await self.search(query)

    async def close(self) -> None:
        """Release provider resources. Providers without resources do nothing."""

    async def __aenter__(self) -> "DiscoveryProvider":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

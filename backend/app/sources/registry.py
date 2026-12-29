from app.sources.base import BaseJobSourceAdapter
from app.sources.greenhouse import GreenhouseAdapter
from app.sources.himalayas import HimalayasAdapter
from app.sources.jobicy import JobicyAdapter
from app.sources.lever import LeverAdapter
from app.sources.weworkremotely import WeWorkRemotelyAdapter

ADAPTERS: dict[str, type[BaseJobSourceAdapter]] = {
    GreenhouseAdapter.provider: GreenhouseAdapter,
    LeverAdapter.provider: LeverAdapter,
    HimalayasAdapter.provider: HimalayasAdapter,
    JobicyAdapter.provider: JobicyAdapter,
    WeWorkRemotelyAdapter.provider: WeWorkRemotelyAdapter,
}


def get_adapter(provider: str, identifier: str, company_name: str) -> BaseJobSourceAdapter:
    try:
        adapter_cls = ADAPTERS[provider]
    except KeyError as exc:
        raise ValueError(f"No adapter registered for provider '{provider}'") from exc
    return adapter_cls(identifier=identifier, company_name=company_name)

"""口径库计算函数注册表。

驾驶舱与业务员工作台都按 code 取函数，保证两处数字来自同一实现：
    spec = registry.get("DASH-OCC-001")
    value = spec.fn(site, as_of)

注册是纯内存的、导入即生效（见 app/metrics/occupancy.py 的装饰器）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from app.metrics.caliber import CALIBER_VERSION


@dataclass(frozen=True)
class MetricSpec:
    code: str
    name: str
    unit: str
    description: str
    fn: Callable[..., Any] = field(compare=False, repr=False)
    dependencies: tuple[str, ...] = ()
    version: str = CALIBER_VERSION

    def to_public(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "unit": self.unit,
            "description": self.description,
            "dependencies": list(self.dependencies),
            "version": self.version,
        }


_REGISTRY: dict[str, MetricSpec] = {}


class MetricNotFound(KeyError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def metric(
    code: str,
    name: str,
    *,
    unit: str,
    description: str,
    dependencies: tuple[str, ...] = (),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """把一个口径计算函数登记到注册表。重复登记同一 code 直接报错。"""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        if code in _REGISTRY:
            raise RuntimeError(f"metric code already registered: {code}")
        _REGISTRY[code] = MetricSpec(
            code=code,
            name=name,
            unit=unit,
            description=description,
            fn=fn,
            dependencies=dependencies,
        )
        return fn

    return decorator


def get(code: str) -> MetricSpec:
    try:
        return _REGISTRY[code]
    except KeyError as exc:  # pragma: no cover - 仅防御
        raise MetricNotFound(code) from exc


def codes() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def catalog() -> list[dict]:
    return [spec.to_public() for spec in sorted(_REGISTRY.values(), key=lambda s: s.code)]


def evaluate(code: str, **kwargs: Any) -> Any:
    return get(code).fn(**kwargs)

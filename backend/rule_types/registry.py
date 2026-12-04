"""묶음별 규칙 종류를 이름으로 찾는 등록부."""

from .base import RuleType
from .between import BETWEEN_TYPES
from .daily import DAILY_TYPES
from .person import PERSON_TYPES
from .request import REQUEST_TYPES

REGISTRY: dict[str, RuleType] = {
    entry.name: entry for entry in (*DAILY_TYPES, *PERSON_TYPES, *REQUEST_TYPES, *BETWEEN_TYPES)
}

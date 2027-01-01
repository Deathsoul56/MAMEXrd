from collections import OrderedDict
from typing import Callable, Generic, Hashable, Iterator, Optional, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class LRUCache(Generic[K, V]):
    """Caché de menos usados recientemente, acotada por número de entradas y, opcionalmente, por bytes.

    Los valores pueden ser None (se usa para recordar "no existe"). Un valor cuyo tamaño por sí solo
    supera `max_bytes` no se guarda.
    """

    def __init__(
        self,
        max_items: int,
        max_bytes: Optional[int] = None,
        sizeof: Optional[Callable[[Optional[V]], int]] = None,
    ):
        self.max_items = max_items
        self.max_bytes = max_bytes
        self._sizeof = sizeof or (lambda value: 0)
        self._items: "OrderedDict[K, Optional[V]]" = OrderedDict()
        self._total_bytes = 0

    @property
    def total_bytes(self) -> int:
        return self._total_bytes

    def get(self, key: K, default: Optional[V] = None) -> Optional[V]:
        """Devuelve el valor y lo marca como el más reciente."""
        if key not in self._items:
            return default
        self._items.move_to_end(key)
        return self._items[key]

    def put(self, key: K, value: Optional[V]) -> bool:
        """Guarda el valor y expulsa los menos usados. Devuelve False si es demasiado grande para la caché."""
        size = self._sizeof(value)
        if self.max_bytes is not None and size > self.max_bytes:
            return False
        previous_size = self._sizeof(self._items.pop(key, None)) if key in self._items else 0
        self._total_bytes += size - previous_size
        self._items[key] = value
        while len(self._items) > self.max_items or (
            self.max_bytes is not None and self._total_bytes > self.max_bytes
        ):
            _, evicted = self._items.popitem(last=False)
            self._total_bytes -= self._sizeof(evicted)
        return True

    def clear(self) -> None:
        self._items.clear()
        self._total_bytes = 0

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[K]:
        return iter(self._items)

    def __getitem__(self, key: K) -> Optional[V]:
        if key not in self._items:
            raise KeyError(key)
        return self.get(key)

    def __setitem__(self, key: K, value: Optional[V]) -> None:
        self.put(key, value)

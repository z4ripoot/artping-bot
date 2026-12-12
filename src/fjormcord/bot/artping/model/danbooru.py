from dataclasses import dataclass


@dataclass(frozen=True)
class DanbooruArtist:
    id: int
    name: str

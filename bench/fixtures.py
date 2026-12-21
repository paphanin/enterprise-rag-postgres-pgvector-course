"""Original, deterministic public workshop corpus. No model or DB imports."""

import csv
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5


VERSION = "campus-v1"
TENANTS = UUID(int=1), UUID(int=2)
_DATA = Path(__file__).with_name("data")


@dataclass(frozen=True)
class Document:
    tenant_id: UUID
    source_uri: str
    title: str
    content: str

    @property
    def document_id(self) -> UUID:
        return uuid5(NAMESPACE_URL, self.source_uri)


@dataclass(frozen=True)
class Case:
    id: str
    tenant_id: UUID
    query: str
    direction: str
    kind: str
    group: str
    expected: tuple[UUID, ...]
    rationale: str


def _rows(table):
    with (_DATA / f"{table}-v1.tsv").open(encoding="utf-8", newline="") as file:
        yield from csv.DictReader(file, delimiter="\t")


def _document(tenant, slug, title, content):
    uri = f"synthetic://{VERSION}/{tenant}/{slug}"
    return Document(TENANTS[int(tenant) - 1], uri, title, content)


# Branch registers intentionally reuse terms and titles from the catalogue.
# These records cover inventory, never the public-facing policies being asked for.
_BRANCHES = (
    "Alder Hall", "East Reading Room", "Boat Yard", "Lower Pool", "River Park",
    "North Observatory", "Race Pavilion", "West Reading Room", "Harvest Barn",
    "Clay Studio", "Clock House", "Open Air Cinema", "Map Archive", "Library",
    "Print Shop", "Orchard", "Sculpture Club", "Market", "Music Room", "Dome",
)
_ITEMS = (
    "clay sample", "clay cup", "pole lamp", "sewing pattern", "wooden boat",
    "metal boat", "concert poster", "hand press", "route map", "canoe paddle",
    "apple crate", "library card", "rain cover", "telescope mount", "plate rack",
    "loom shuttle", "drum case", "flute case", "chess board", "glaze sample",
    "sampling net", "display envelope", "indigo swatch", "reed basket",
)
_NOTES = (
    "The packing list still shows the old shelf code. A pencil note on the inner cover records the change.",
    "Volunteers checked the original drawing against the physical item and found the scale to be correct.",
    "A duplicate tag from the display case was filed in a pocket on the back of the register.",
    "When the exhibit moves, the lending branch will retain the original set of photographs.",
    "The pale marks along the lower edge were already visible in the photographs taken at accession.",
    "Two students copied the handwritten label into the public catalogue during their placement.",
    "The curator requested a second picture with the case open to show the lining clearly.",
    "An older edition of the catalogue uses the maker's initials instead of a family name.",
    "A line drawing on tracing paper illustrates how the item fits in the exhibition case.",
    "A paper sleeve now separates the label from the sample so readers can inspect both sides.",
    "The group considered pairing this exhibit with a modern example from a neighbouring branch.",
    "Staff compared the dimensions in the register against the measurements taken during the move.",
    "The original wrapping bears a faded blue stamp associated with an earlier inventory.",
    "The handwritten notes mention a second item that went to a different branch in the same year.",
    "At the next inspection, check whether the artist's signature is visible under natural light.",
    "Photographs from the autumn showcase include a view of the reverse side and a scale drawing.",
    "A shallow tray was added so that the viewing panel could be opened without disturbing the mount.",
    "A visitor supplied a postcard showing the earlier display, now filed beside the accession notes.",
    "The lending register identifies the collection as a gift from a local group of retired teachers.",
    "An envelope in the archive holds the original invoice and a copy of the maker's catalogue.",
    "The volunteer who assembled the display recorded the order of the labels in a pocket notebook.",
    "The previous catalogue entry included the weight of the box in the total recorded weight.",
    "A replacement copy of the label was printed on cream paper to match the original card.",
    "The temporary exhibit once stood near the main entrance before moving to the reading alcove.",
    "The local history circle prepared a short commentary to accompany the display during open days.",
    "Researchers requested a comparison with the version pictured in the spring exhibition brochure.",
    "A magnified photograph reveals a small mark on the label that looks like a star.",
    "A member of the original workshop supplied an alternative spelling for the maker's surname.",
    "The storage diagram includes the empty space reserved for a companion piece still on loan.",
    "A leaflet printed for the anniversary exhibition mentions this item in its opening paragraph.",
    "Two versions of the display notes survive, one bound into the register and one loose.",
    "Visitors can consult the sketchbook in the reading corner when the exhibit is in storage.",
    "The maker kept a second set of tools in a travel case for demonstrations at nearby schools.",
    "An early draft of the workshop guide listed the materials needed to reproduce this piece.",
)


def _register(i: int, tenant: int) -> Document:
    branch = _BRANCHES[i % len(_BRANCHES)]
    item = _ITEMS[(i // len(_BRANCHES) + i * 7) % len(_ITEMS)]
    title = f"{branch} inventory"
    wing = ("Linden", "Jasmine")[tenant - 1]
    article = "an" if item[0] in "aeiou" else "a"
    lead = f"{branch} catalogued {article} {item} from the {wing} collection on shelf {i % 47 + 1}."
    # Deterministic variation includes long passages that exercise the token cap.
    length = len(_NOTES) if i % 113 == 0 else (0, 1, 3, 1, 7, 2, 0, 4, 1, 2)[i % 10]
    notes = [_NOTES[(i + tenant + j * 13) % len(_NOTES)] for j in range(length)]
    return _document(tenant, f"register-{i:03}", title, " ".join([lead, *notes]))


def documents() -> list[Document]:
    """512 sources per tenant. Pilot on the first 128, never on held-out sources."""
    labels = {"heldout": [], "dev": []}
    for row in _rows("catalog"):
        labels[row["split"]].append(
            _document(row["tenant"], row["slug"], row["title"], row["content"])
        )
    registers = [_register(i, t) for i in range(478) for t in (1, 2)]
    # Start with both short and over-budget documents for batch parity checks.
    return registers[2:6] + registers[:2] + labels["dev"] + registers[6:] + labels["heldout"]


# Ask a subset of primary questions again under the other identity. The only
# known matching document is unauthorized, so these have no relevant documents.
_CROSS_TENANT = {"wallet", "lantern", "kites", "pond", "loom", "canoe", "rice", "ferry"}


def cases(split: str) -> list[Case]:
    if split not in {"dev", "heldout"}:
        raise ValueError("Unknown fixture split")
    result = []
    for row in _rows("catalog"):
        if row["split"] != split:
            continue
        slug, lang = row["slug"], row["lang"]
        doc = _document(row["tenant"], slug, row["title"], row["content"])
        for source, query in [(lang, row["query"]), ("th" if lang == "en" else "en", row["paired"])]:
            if query:
                result.append(Case(
                    f"{slug}-{source}", doc.tenant_id, query, f"{source}-{lang}",
                    row["kind"], slug, (doc.document_id,), row["rationale"]
                ))
        if slug in _CROSS_TENANT:
            other = TENANTS[1] if doc.tenant_id == TENANTS[0] else TENANTS[0]
            result.append(Case(
                f"{slug}-other", other, row["query"], f"{lang}-{lang}", "cross-tenant",
                slug, (), "The labelled source belongs exclusively to the other tenant."
            ))
    for row in _rows("unknown"):
        if row["split"] == split:
            slug, lang = row["slug"], row["lang"]
            result.append(Case(
                f"unknown-{slug}", TENANTS[int(row["tenant"]) - 1], row["query"],
                f"{lang}-{lang}", "unknown", slug, (), row["rationale"]
            ))
    return result


def _digest(rows):
    data = json.dumps(rows, default=str, sort_keys=True, separators=(",", ":"))
    return sha256(data.encode("utf-8")).hexdigest()


def fingerprints() -> dict[str, str]:
    """Fingerprint logical records including their order, independent of line endings."""
    return {
        "corpus": _digest([dict(asdict(d), document_id=d.document_id) for d in documents()]),
        "dev": _digest([asdict(c) for c in cases("dev")]),
        "heldout": _digest([asdict(c) for c in cases("heldout")]),
    }

"""Bounded candidate paging. Filtering/sorting belongs to the injected row store."""

from collections import OrderedDict

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor

from ibd_analysis.contracts import CandidatePair, CandidateRows, CutFlag


def number(value) -> str:
    return "unknown / 없음" if value is None else str(value)


def flags(mask: int, enum=CutFlag) -> str:
    return " | ".join(flag.name for flag in enum if mask & flag.value) or "없음"


class CandidateTableModel(QAbstractTableModel):
    PairRole = Qt.ItemDataRole.UserRole + 1
    PairIdRole = Qt.ItemDataRole.UserRole + 2
    load_failed = Signal(str)
    columns = (
        ("pair_id", "Stable pair ID"),
        ("part", "Part"),
        ("prompt_entry", "Prompt entry"),
        ("delayed_entry", "Delayed entry"),
        ("dt_ns", "Δt [μs]"),
        ("prompt_energy", "Prompt Q/E [행 단위]"),
        ("delayed_energy", "Delayed Q/E [행 단위]"),
        ("prompt_tag", "Prompt OR"),
        ("delayed_tag", "Delayed OR"),
        ("selection_state", "선택 상태"),
        ("context", "관측 context"),
        ("failed_mask", "제외 이유"),
    )

    def __init__(self, rows: CandidateRows, config_hash: str, parts: dict, parent=None):
        super().__init__(parent)
        self.rows = rows
        self.config_hash = config_hash
        self.parts = parts
        # Small pages also keep cold, contract-validating stores responsive on selection.
        self.page_size = 32
        self.max_pages = 16
        self._pages = OrderedDict()
        self._errors = set()
        self._count = rows.row_count()

    @property
    def cached_row_count(self):
        return sum(len(page) for page in self._pages.values())

    def replace_rows(self, rows: CandidateRows):
        count = rows.row_count()
        self.beginResetModel()
        self.rows, self._count = rows, count
        self._pages.clear()
        self._errors.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self._count

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def pair_at(self, row: int) -> CandidatePair:
        if not 0 <= row < self._count:
            raise IndexError(row)
        page_number, within = divmod(row, self.page_size)
        if page_number not in self._pages:
            offset = page_number * self.page_size
            limit = min(self.page_size, self._count - offset)
            page = tuple(self.rows.get_rows(offset, limit))
            if len(page) != limit:
                raise ValueError("candidate store returned an incomplete page")
            if any(p.config_hash != self.config_hash for p in page):
                raise ValueError("candidate page has a stale config hash")
            self._pages[page_number] = page
            while len(self._pages) > self.max_pages:
                self._pages.popitem(last=False)
        self._pages.move_to_end(page_number)
        return self._pages[page_number][within]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.column() < len(self.columns):
            return None
        if role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.ForegroundRole,
            self.PairRole,
            self.PairIdRole,
        ):
            return None
        try:
            pair = self.pair_at(index.row())
        except (ValueError, LookupError, OSError) as exc:
            message = str(exc)
            if message not in self._errors:
                self._errors.add(message)
                self.load_failed.emit(message)
            return "조회 오류" if role == Qt.ItemDataRole.DisplayRole else None
        if role == self.PairRole:
            return pair
        if role == self.PairIdRole:
            return pair.pair_id
        if role == Qt.ItemDataRole.ToolTipRole:
            return pair.to_json()
        if role == Qt.ItemDataRole.ForegroundRole:
            if "unknown" in (pair.prompt_tag, pair.delayed_tag, pair.context):
                return QColor("#946000")
            if pair.selection_state == "rejected":
                return QColor("#944338")
            return None
        key = self.columns[index.column()][0]
        if key == "part":
            return number(self.parts.get(pair.prompt.file_id))
        if key in ("prompt_entry", "delayed_entry"):
            return str(getattr(pair, key.split("_")[0]).entry_index)
        if key == "dt_ns":
            # Decimal text formatting avoids roundoff for large integer IDs/times.
            return f"{pair.dt_ns // 1000}.{pair.dt_ns % 1000:03d}"
        if key.endswith("_energy"):
            energy = getattr(pair, key)
            return f"{number(energy.value)} {energy.unit} ({energy.status})"
        if key == "failed_mask":
            return flags(pair.failed_mask)
        return str(getattr(pair, key))

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.columns):
                return self.columns[section][1]
            return str(section + 1)
        return None

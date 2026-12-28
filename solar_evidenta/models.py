"""Obiectele de date folosite în toată aplicația."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date


@dataclass
class MeterRegister:
    id: int
    code: str
    name: str
    kind: str  # import | export | production | other
    active: bool = True
    sort: int = 0


@dataclass
class MeterReading:
    register_id: int
    read_on: date
    value: float
    note: str | None = None
    id: int | None = None


@dataclass
class InvoiceLine:
    """Un rând de consum de pe factură. Când tariful se schimbă în timpul lunii,
    factura are mai multe rânduri (ex. 261 kWh × 3,95 + 40 kWh × 4,99)."""
    index_start: float | None = None
    index_end: float | None = None
    price: float | None = None
    period: str | None = None   # text liber, ca pe factură: „31.10.2026–26.11.2026”

    @property
    def kwh(self) -> float | None:
        if self.index_start is None or self.index_end is None:
            return None
        return self.index_end - self.index_start

    @property
    def cost(self) -> float | None:
        return self.kwh * self.price if self.kwh is not None and self.price is not None else None


@dataclass
class Invoice:
    month: str  # YYYY-MM
    index_start: float | None = None
    index_end: float | None = None
    buy_price: float | None = None
    injected_kwh: float | None = None
    sell_price: float | None = None
    injected_lei: float | None = None
    retained_kwh: float | None = None
    retained_lei: float | None = None
    compensation_lei: float | None = None
    adjustment_lei: float | None = None
    note: str | None = None
    lines: list[InvoiceLine] = field(default_factory=list)  # rânduri cu tarife diferite

    @classmethod
    def column_names(cls) -> list[str]:
        """Coloanele din tabelul invoices (rândurile stau în invoice_lines)."""
        return [f.name for f in fields(cls) if f.name != "lines"]

    def normalize(self) -> None:
        """Din rânduri completează indexul de început/sfârșit și prețul mediu."""
        full = [ln for ln in self.lines if ln.kwh is not None]
        if not full:
            self.lines = []
            return
        self.index_start = full[0].index_start
        self.index_end = full[-1].index_end
        kwh = sum(ln.kwh for ln in full)
        if all(ln.price is not None for ln in full) and kwh:
            self.buy_price = round(sum(ln.cost for ln in full) / kwh, 4)

    # --- valori derivate -------------------------------------------------
    @property
    def consumed_kwh(self) -> float | None:
        full = [ln.kwh for ln in self.lines if ln.kwh is not None]
        if full:
            return sum(full)
        if self.index_start is None or self.index_end is None:
            return None
        return self.index_end - self.index_start

    @property
    def cost_lei(self) -> float | None:
        if self.lines and all(ln.cost is not None for ln in self.lines):
            return sum(ln.cost for ln in self.lines)
        if self.consumed_kwh is None or self.buy_price is None:
            return None
        return self.consumed_kwh * self.buy_price

    @property
    def injected_lei_effective(self) -> float | None:
        if self.injected_lei is not None:
            return self.injected_lei
        if self.injected_kwh is not None and self.sell_price is not None:
            return self.injected_kwh * self.sell_price
        return None

    @property
    def injected_total_kwh(self) -> float | None:
        """Tot ce a ajuns în rețea: achitat + reținut."""
        if self.injected_kwh is None and self.retained_kwh is None:
            return None
        return (self.injected_kwh or 0) + (self.retained_kwh or 0)


@dataclass
class MonthSummary:
    @property
    def benefit_lei(self) -> float | None:
        """Câștigul adus de panouri, metoda standard: primit + economisit.

        E diferența față de cum ar fi fost fără panouri: atunci plăteați (plătit + economisit),
        acum rămâne (plătit − primit). Factura de curent nu se scade: ar fi existat oricum.
        """
        if self.income_lei is None and self.self_consumed_value_lei is None:
            return None
        return (self.income_lei or 0.0) + (self.self_consumed_value_lei or 0.0)

    month: str  # YYYY-MM
    produced_kwh: float | None = None          # suma zilelor (aplicație)
    production_days: int = 0                   # câte zile au date
    days_in_month: int = 0
    meter_deltas: dict[str, float] = field(default_factory=dict)  # kind -> kWh
    invoice: Invoice | None = None
    consumed_kwh: float | None = None          # din rețea (factură, altfel contor)
    cost_lei: float | None = None
    injected_kwh: float | None = None          # în rețea (factură, altfel contor)
    injected_lei: float | None = None
    self_consumed_kwh: float | None = None     # produs - injectat
    self_consumed_value_lei: float | None = None
    exported_kwh: float | None = None          # plecat fizic în rețea: contorul 2.8.0, altfel factura
    exported_source: str = ""                  # contor | contor (estimat…) | factură
    meter_export_kwh: float | None = None      # dat în rețea după contor, pe toată luna
    meter_import_kwh: float | None = None      # cumpărat după contor, pe toată luna
    meter_estimated: bool = False              # un capăt de lună e calculat între două citiri
    buy_price: float | None = None             # prețul folosit la „economisit”
    self_raw_kwh: float | None = None          # produs − dat în rețea, înainte de corecție
    self_unsolved_kwh: float = 0.0             # minusul care nu a încăput în lunile vecine
    self_note: str = ""                        # de ce „folosit direct” e corectat sau necunoscut
    house_consumption_kwh: float | None = None  # din rețea + din panouri
    balance_lei: float | None = None           # sold cumulat la sfârșitul lunii
    income_lei: float | None = None            # primit de la furnizor + compensații
    cash_net_lei: float | None = None          # bani reali: primit − plătit consum
    gain_lei: float | None = None              # ieșim în plus: primit + economie − plătit
    produced_source: str = ""                  # "zile" | "contor aplicație" | ""
    # aceeași mărime din surse diferite: {"produced": {"Aplicație (zile)": 150, ...}}
    sources: dict[str, dict[str, float]] = field(default_factory=dict)
    # mărimile la care sursele diferă peste toleranță -> text explicativ
    mismatches: dict[str, str] = field(default_factory=dict)
    checks: list[str] = field(default_factory=list)

    @property
    def year(self) -> int:
        return int(self.month[:4])

    @property
    def month_no(self) -> int:
        return int(self.month[5:7])

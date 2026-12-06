"""Versioned, database-ready output schemas for pump tender extraction."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

NOT_STATED = "NOT STATED IN TENDER"
Severity = Literal["CRITICAL", "HIGH", "ROUTINE"]


class MOCSpec(BaseModel):
    """Materials of construction for pump wetted and rotating parts."""

    casing: str = NOT_STATED
    impeller: str = NOT_STATED
    shaft: str = NOT_STATED
    seal: str = NOT_STATED
    bearings: str = NOT_STATED


class PumpSpec(BaseModel):
    """Technical requirements for one distinct pump type (Part A)."""

    pump_name: str
    pump_type: str = NOT_STATED
    data_sheet_ref: str = NOT_STATED
    tag_nos: list[str] = Field(default_factory=list)
    qty_working: Optional[int] = None
    qty_standby: Optional[int] = None
    qty_total: Optional[int] = None

    # Normalized SI numeric columns for cross-tender database querying (None when unstated)
    flow_rate_m3hr: Optional[float] = None
    head_m: Optional[float] = None
    motor_rating_kw: Optional[float] = None
    npsh_required_m: Optional[float] = None
    npsh_available_m: Optional[float] = None
    efficiency_pct: Optional[float] = None
    speed_rpm: Optional[float] = None
    specific_gravity: Optional[float] = None
    liquid_temp_c: Optional[float] = None
    viscosity_cp: Optional[float] = None

    # Raw tender strings & traceable descriptions
    flow_rate_raw: str = NOT_STATED
    head_raw: str = NOT_STATED
    motor_raw: str = NOT_STATED
    suction_conditions: str = NOT_STATED
    liquid_handled: str = NOT_STATED
    solids_handling: str = NOT_STATED
    flange_size: str = NOT_STATED
    moc: MOCSpec = Field(default_factory=MOCSpec)
    voltage_supply: str = NOT_STATED
    starting_method: str = NOT_STATED
    applicable_standards: list[str] = Field(default_factory=list)
    approved_makes: list[str] = Field(default_factory=list)
    special_requirements: list[str] = Field(default_factory=list)
    source_files: list[str] = Field(default_factory=list)


class BidCondition(BaseModel):
    """Non-technical tender condition ranked by disqualification severity (Part B)."""

    severity: Severity = "ROUTINE"
    category: str
    text: str
    clause_ref: str = NOT_STATED
    source: str = ""
    numeric_inr: Optional[float] = None


class CorrigendumDiff(BaseModel):
    """Recorded amendment applied by a corrigendum or addendum."""

    field: str
    original: str = NOT_STATED
    revised: str
    source: str
    affects_pumps: bool = False


class DiscrepancyAlert(BaseModel):
    """Inconsistency, missing critical data, un-reissued BOQ, or unrealistic value flag."""

    severity: Severity = "HIGH"
    title: str
    detail: str
    source: str = ""


class SiteWaterConditions(BaseModel):
    """Site, meteorological, sump-level, and liquid/water quality metadata."""

    altitude: str = NOT_STATED
    ambient_temperature: str = NOT_STATED
    liquid: str = NOT_STATED
    specific_gravity: Optional[float] = None
    ph: str = NOT_STATED
    turbidity_tss: str = NOT_STATED
    sump_low_level: str = NOT_STATED
    sump_high_level: str = NOT_STATED
    water_quality_ref: str = NOT_STATED


class OtherEquipment(BaseModel):
    """Non-pump scope isolated from the pump selection matrix."""

    name: str
    qty: Optional[int] = None
    category: str = "Ancillary equipment"
    source: str = ""


class PartAOutput(BaseModel):
    pumps: list[PumpSpec] = Field(default_factory=list)
    site: SiteWaterConditions = Field(default_factory=SiteWaterConditions)
    other_equipment: list[OtherEquipment] = Field(default_factory=list)


class PartBOutput(BaseModel):
    conditions: list[BidCondition] = Field(default_factory=list)
    corrigenda: list[CorrigendumDiff] = Field(default_factory=list)
    alerts: list[DiscrepancyAlert] = Field(default_factory=list)
    estimated_cost_inr: Optional[float] = None
    emd_inr: Optional[float] = None
    tender_fee_inr: Optional[float] = None
    bid_due_date: str = NOT_STATED
    pre_bid_date: str = NOT_STATED


class TenderExtractionResult(BaseModel):
    """Top-level database-ready schema returned by the extraction pipeline."""

    schema_version: str = "1.1.0"
    tender_title: str = NOT_STATED
    files_processed: list[str] = Field(default_factory=list)
    quarantined_sheets: list[str] = Field(default_factory=list)
    reference_only_files: list[str] = Field(default_factory=list)
    reference_only_sheets: list[str] = Field(default_factory=list)
    part_a: PartAOutput = Field(default_factory=PartAOutput)
    part_b: PartBOutput = Field(default_factory=PartBOutput)

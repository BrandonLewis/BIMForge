"""Embed a CanonicalSchedule into an IFC as 4D data (4D staging spec, slice 2).

Authors one `IfcWorkSchedule` (idempotent by name), an `IfcTask` tree from
the WBS (`IfcRelNests`), `IfcTaskTime` schedule dates, an `IfcWorkCalendar`
from the canonical work-week + holidays, `IfcRelSequence` from dependencies
(with lag), and a link from each task to the elements whose classification
code is in the task's `bid_item_codes` — the same classification-code spine
`ifc_takeoff` reads (docs/ifc-takeoff-contract.md), pointed the other way.
What a task builds is its OUTPUT (#60): IfcRelAssignsToProduct, the task
related, the element relating. What a DEMOLITION / DISMANTLE / DISPOSAL /
REMOVAL task takes away is its INPUT (#182): IfcRelAssignsToProcess, the
element related, the task relating, as IFC and the earthwork naming standard
have it (terrain.attach). An IfcEarthworksCut or IfcEarthworksFill is the
work done, so it stays an output under any task. The KML/KMZ TimeSpan
writer reads these dates.

What is derived from an earthwork follows its task (G.10h, `link_derived`):
the excavation and backfill grades are outputs of the tasks that make their
cut and fill, the ground a dig takes away (EXCAVATEDMATERIAL) is an input of
the dig, and an excavation grade is an input of the task that places the
backfill filling that cut (`bimforge.bim.fills`), so it lasts while the pit
is open. A dig goes on a CONSTRUCTION task: it makes the pit and its grade.

Issue #335 adds what a re-planning consumer needs back out: each task's
`Bimforge_Task` (canonical TaskId + Wbs, since Identification carries the
wbs-or-id that cost5d and Bonsai key on), PredefinedType (task_type),
Description (notes), a ScheduleDuration, owner bid items as classification
references under `BID_ITEM_CLASSIFICATION`, and one IfcWorkCalendar per named
task calendar — its blackouts as yearly ExceptionTimes — assigned to its tasks
with IfcRelAssignsToControl. The project calendar controls the root tasks
the same way (C.4). `schedule_read.read_schedule` is the inverse.

Deterministic authoring via `ifcopenshell.api.sequence`; no MCP, no network.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

import ifcopenshell.api.control as ctl
import ifcopenshell.api.owner as owner
import ifcopenshell.api.pset as pset_api
import ifcopenshell.api.sequence as sq
import ifcopenshell.guid

from bimforge.bim.ifc_takeoff import classifications_of
from bimforge.bim.schedule_model import check_schedule_type, parse_month_day
from bimforge.bim import stable_ids

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bimforge.bim.schedule_model import CanonicalSchedule

# CanonicalSchedule dependency codes -> IfcRelSequence.SequenceType
SEQ_TYPE = {"FS": "FINISH_START", "SS": "START_START",
            "FF": "FINISH_FINISH", "SF": "START_FINISH"}

# The IfcClassification a task's owner bid item numbers are referenced under
# (ScheduleTask.bid_items). Separate from the elements' pay-code system and
# cost5d's "Estimate cost codes", so no reader confuses the three.
BID_ITEM_CLASSIFICATION = "Owner bid items"

# The canonical task id and WBS. IfcTask.Identification keeps the wbs-or-id
# it always carried (cost5d and Bonsai key on it), so the id needs a home.
# Not "Pset_" (reserved for buildingSMART's sets); models written by 0.1.88
# or earlier carry "Pset_BimforgeTask", which schedule_read still reads.
TASK_PSET = "Bimforge_Task"

# Named task calendars are "<schedule> calendar: <key>"; the project calendar
# is "<schedule> calendar".
CALENDAR_SEP = ": "

# A blackout's yearly ExceptionTimes carry this name, so a reader rebuilds
# the window exactly rather than re-merging the days.
BLACKOUT_PREFIX = "blackout "

_MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)   # leap year

# The working day a task's IfcTaskTime dates are written in (C.4): it
# starts at the start of its first day and finishes at the end of its last.
DAY_START = "08:00:00"
DAY_FINISH = "17:00:00"

# Task types under which a task takes its elements away, so they are its
# inputs, not its outputs (#182).
# DISPOSAL too, as schedule_state.VANISH has it.
REMOVAL_TYPES = frozenset({"DEMOLITION", "DISMANTLE", "DISPOSAL", "REMOVAL"})

# What earthwork does, not what it takes away: an output under any task.
_ALWAYS_OUTPUTS = ("IfcEarthworksCut", "IfcEarthworksFill")


def _always_output(el) -> bool:
    """An earthworks cut or fill, or a dig written unhosted (#364: an
    IfcEarthworksElement with ObjectType EXCAVATION, until federate voids
    its ground with it, #209)."""
    return any(el.is_a(c) for c in _ALWAYS_OUTPUTS) or (
        el.is_a("IfcEarthworksElement")
        and (getattr(el, "ObjectType", None) or "").upper() == "EXCAVATION")


@dataclass
class EmbedReport:
    schedule_name: str
    tasks: int = 0
    tasks_timed: int = 0
    sequences: int = 0
    assignments: int = 0                 # task<->element links, both kinds
    input_assignments: int = 0           # of those, removals' inputs (#182)
    derived_assignments: int = 0         # grades and dug ground (G.10h)
    calendars: int = 0                   # named task calendars authored
    bid_item_links: int = 0              # task->owner bid item references
    assigned_elements: int = 0           # distinct elements assigned
    codes_without_elements: list = field(default_factory=list)
    selectors_without_elements: list = field(default_factory=list)
    unscheduled_elements: list = field(default_factory=list)
    start_time: date | None = None       # the IfcWorkSchedule's StartTime
    start_from: str = ""                 # "start_date", "earliest task", "none"
    schedule_type: str = ""              # its PredefinedType (#37)

    @property
    def unscheduled_element_count(self) -> int:
        return len(self.unscheduled_elements)


def _iso_date(value: str | None):
    return date.fromisoformat(value[:10]) if value else None


def _schedule_start(sched: CanonicalSchedule) -> tuple[date, str]:
    """(StartTime, where it came from). IfcWorkSchedule.StartTime is
    mandatory, and ifcopenshell fills a missing one with now(): the moment
    the file was written, which a consumer reads as the schedule's start
    (#36). A source without a project start (a gw file without start_date,
    an XER without plan_start_date) starts at its earliest dated task. One
    with no date anywhere (an estimate's activities before they are
    scheduled) has no start to give: it gets today's date, marked "none" so
    the caller says so."""
    if sched.start_date:
        return _iso_date(sched.start_date), "start_date"
    starts = [_iso_date(t.start) for t in sched.tasks if t.start]
    if not starts:
        return date.today(), "none"
    return min(starts), "earliest task"


def _all_tasks(ws) -> list:
    """Every IfcTask under a work schedule: its roots and their nested tree."""
    out, stack = [], [o for rel in ws.Controls or []
                      for o in rel.RelatedObjects if o.is_a("IfcTask")]
    while stack:
        task = stack.pop()
        out.append(task)
        for rel in getattr(task, "IsNestedBy", None) or []:
            stack.extend(o for o in rel.RelatedObjects if o.is_a("IfcTask"))
    return out


def _detach_bid_items(model, task) -> None:
    """Unlink a task from its owner bid item references before it is removed.

    `sequence.remove_task` leaves classification associations alone, which
    would strand an IfcRelAssociatesClassification with no objects (an
    invalid file) on every re-run.
    """
    for assoc in list(getattr(task, "HasAssociations", None) or []):
        if not assoc.is_a("IfcRelAssociatesClassification"):
            continue
        ref = assoc.RelatingClassification
        src = getattr(ref, "ReferencedSource", None)
        if not (src and src.is_a("IfcClassification")
                and src.Name == BID_ITEM_CLASSIFICATION):
            continue
        others = [o for o in assoc.RelatedObjects if o != task]
        if others:
            assoc.RelatedObjects = others
            continue
        model.remove(assoc)
        if not model.get_inverse(ref):
            model.remove(ref)


def _remove_schedule_named(model, name: str) -> None:
    """Drop an existing schedule (and its tasks) so re-runs replace by name."""
    for ws in list(model.by_type("IfcWorkSchedule")):
        if ws.Name != name:
            continue
        for task in _all_tasks(ws):
            _detach_bid_items(model, task)
        for rel in ws.Controls or []:
            for task in list(rel.RelatedObjects):
                if task.is_a("IfcTask"):
                    sq.remove_task(model, task)
        sq.remove_work_schedule(model, ws)
    # this run authors "<name> calendar" and "<name> calendar: <key>"; drop
    # prior ones so re-runs don't leave orphan calendars (the schedule/tasks
    # above are already gone).
    project = f"{name} calendar"
    for cal in list(model.by_type("IfcWorkCalendar")):
        if cal.Name == project or (cal.Name or "").startswith(
                project + CALENDAR_SEP):
            sq.remove_work_calendar(model, cal)


def blackout_spans(frm: str, to: str) -> list[tuple[list[int], list[int]]]:
    """A yearly MM-DD..MM-DD window as (months, days) products, in order.

    IFC's YEARLY_BY_DAY_OF_MONTH pattern selects every day whose month is in
    MonthComponent AND whose day is in DayComponent, so one pattern can only
    hold a rectangle. A window is at most three: the partial first month,
    the whole months between, and the partial last month. A `to` before
    `frm` wraps the year end; `to` the day before `frm` is the whole year.
    """
    (m1, d1), (m2, d2) = parse_month_day(frm), parse_month_day(to)
    if (m2, d2) < (m1, d1):
        # wraps; m1 == m2 lists that month twice (its tail, then its head)
        months = list(range(m1, 13)) + list(range(1, m2 + 1))
    else:
        months = list(range(m1, m2 + 1))
    spans: list[tuple[list[int], list[int]]] = []
    full: list[int] = []
    last = len(months) - 1
    for i, m in enumerate(months):
        lo = d1 if i == 0 else 1
        hi = d2 if i == last else _MONTH_DAYS[m - 1]
        if lo == 1 and hi == _MONTH_DAYS[m - 1]:
            full.append(m)
            continue
        if full:
            spans.append((full, list(range(1, 32))))
            full = []
        spans.append(([m], list(range(lo, hi + 1))))
    if full:
        spans.append((full, list(range(1, 32))))
    return spans


def _add_calendar(model, cal_spec, name: str):
    """One IfcWorkCalendar: weekly work days, holidays, yearly blackouts.

    `cal_spec` is the CanonicalSchedule itself (the project calendar) or one
    of its named `Calendar`s — both carry work_weekdays and holidays.
    """
    cal = sq.add_work_calendar(model, name=name)
    stable_ids.assign(model, cal, f"calendar/{name}")
    if cal_spec.work_weekdays:
        wt = sq.add_work_time(model, cal, time_type="WorkingTimes")
        rp = sq.assign_recurrence_pattern(model, wt, recurrence_type="WEEKLY")
        # canonical weekdays are 0=Mon..6=Sun; IFC WeekdayComponent is 1=Mon..7=Sun
        sq.edit_recurrence_pattern(model, rp, attributes={
            "WeekdayComponent": [d + 1 for d in sorted(set(cal_spec.work_weekdays))]})
    for hol in cal_spec.holidays:
        d = _iso_date(hol)
        if d:
            et = sq.add_work_time(model, cal, time_type="ExceptionTimes")
            sq.edit_work_time(model, et, attributes={"Start": d, "Finish": d})
    for b in getattr(cal_spec, "blackouts", None) or []:
        label = f"{BLACKOUT_PREFIX}{b['from']}..{b['to']}"
        for months, days in blackout_spans(b["from"], b["to"]):
            et = sq.add_work_time(model, cal, time_type="ExceptionTimes")
            et.Name = label
            rp = sq.assign_recurrence_pattern(
                model, et, recurrence_type="YEARLY_BY_DAY_OF_MONTH")
            sq.edit_recurrence_pattern(model, rp, attributes={
                "MonthComponent": months, "DayComponent": days})
    return cal


def _task_type(model, value: str | None) -> tuple[str, str | None]:
    """(PredefinedType, ObjectType) for a canonical task_type.

    A type IfcTaskTypeEnum doesn't list is written USERDEFINED with the
    type in ObjectType, as IFC prescribes, and reads back unchanged.
    """
    if not value:
        return "NOTDEFINED", None
    allowed = _task_type_enum(model)
    v = value.upper()
    if v in allowed and v != "USERDEFINED":
        return v, None
    return "USERDEFINED", value


def _task_type_enum(model) -> set[str]:
    import ifcopenshell.ifcopenshell_wrapper as w
    schema = w.schema_by_name(model.schema_identifier)
    return set(schema.declaration_by_name("IfcTaskTypeEnum").enumeration_items())


def _bid_item_refs(model, sched: CanonicalSchedule, task_by_id: dict) -> int:
    """Associate each task with a reference per owner bid item; return links.

    One reference and one IfcRelAssociatesClassification per item number,
    shared by every task that pays it. Built directly rather than through
    `classification.add_reference`, which matches an existing reference by
    Identification alone and would splice tasks into an element's own pay-
    code association (see cost5d._code_reference).
    """
    tasks_by_item: dict[str, list] = defaultdict(list)
    for t in sched.tasks:
        for item in dict.fromkeys(t.bid_items):
            tasks_by_item[str(item)].append(task_by_id[t.id])
    if not tasks_by_item:
        return 0
    classif = next((c for c in model.by_type("IfcClassification")
                    if c.Name == BID_ITEM_CLASSIFICATION), None)
    if classif is None:
        classif = model.create_entity("IfcClassification",
                                      Name=BID_ITEM_CLASSIFICATION)
    links = 0
    for item, tasks in tasks_by_item.items():
        ref = model.create_entity("IfcClassificationReference",
                                  Identification=item, Name=item,
                                  ReferencedSource=classif)
        model.create_entity("IfcRelAssociatesClassification",
                            GlobalId=ifcopenshell.guid.new(),
                            RelatedObjects=tasks, RelatingClassification=ref)
        links += len(tasks)
    return links


def _set_global_id(model, ent, gid: str, tid: str) -> None:
    """Give an IfcTask the GlobalId a consumer read earlier (write-back)."""
    try:
        ok = len(gid) == 22 and ifcopenshell.guid.compress(
            ifcopenshell.guid.expand(gid)) == gid
    except Exception:          # noqa: BLE001 — any decode failure is "bad"
        ok = False
    if not ok:
        raise ValueError(f"task {tid}: global_id {gid!r} is not an IFC GlobalId")
    try:
        clash = model.by_guid(gid)
    except RuntimeError:
        clash = None
    if clash is not None and clash != ent:
        raise ValueError(f"task {tid}: global_id {gid} is already used by "
                         f"{clash.is_a()} '{getattr(clash, 'Name', '')}'")
    ent.GlobalId = gid


def takes_away(task) -> bool:
    """True when `task` takes its elements away (#182): its PredefinedType,
    or a USERDEFINED one's ObjectType, is in REMOVAL_TYPES."""
    kind = getattr(task, "PredefinedType", None)
    if kind == "USERDEFINED":
        kind = (task.ObjectType or "").upper()
    return kind in REMOVAL_TYPES


def link_elements(model, pairs) -> int:
    """Link tasks to their elements, each the way IFC reads it (#182): an
    input (`link_inputs`) when the task takes the element away, else an
    output (`link_outputs`). An earthworks cut or fill, or an unhosted dig,
    is always an output.

    `pairs` is (element, task), in link order; returns how many are inputs.
    """
    inputs, outputs = [], []
    for el, task in pairs:
        removed = takes_away(task) and not _always_output(el)
        (inputs if removed else outputs).append((el, task))
    link_outputs(model, outputs)
    link_inputs(model, inputs)
    return len(inputs)


def _element_inputs(task):
    """The task's IfcRelAssignsToProcess that holds elements, not crews.

    cost5d.assign_crew relates a crew (a resource) to the task the same
    way; that relationship is the crew's, so element inputs never join it
    and a crew never joins this one. None when the task has no such one.
    """
    for rel in getattr(task, "OperatesOn", None) or ():
        if rel.is_a("IfcRelAssignsToProcess") and not any(
                o.is_a("IfcResource") for o in rel.RelatedObjects or ()):
            return rel
    return None


def link_inputs(model, pairs) -> None:
    """Link tasks to the elements they take away (#182): one
    IfcRelAssignsToProcess per task, the task relating, every element it
    removes related.

    `pairs` is (element, task), in link order. The mirror of
    `link_outputs`, built once per task rather than once per pair as
    `sequence.assign_process` would (that call would also add the element
    to whichever relationship the task holds first, a crew's included). A
    task that already holds an element-input relationship has it extended;
    an element the task already takes is not added twice.
    """
    tasks: dict[int, object] = {}
    elements_of: dict[int, list] = {}
    for el, task in pairs:
        tasks[task.id()] = task
        elements_of.setdefault(task.id(), []).append(el)
    for tid, els in elements_of.items():
        task = tasks[tid]
        rel = _element_inputs(task)
        # an element any of the task's input relationships holds (one an
        # older writer shared with a crew, say) is not added again
        held = {o.id() for r in getattr(task, "OperatesOn", None) or ()
                if r.is_a("IfcRelAssignsToProcess")
                for o in r.RelatedObjects or ()}
        new = []
        for el in els:
            if el.id() not in held:
                held.add(el.id())
                new.append(el)
        if not new:
            continue
        if rel:
            rel.RelatedObjects = list(rel.RelatedObjects) + new
            owner.update_owner_history(model, element=rel)
        else:
            model.create_entity(
                "IfcRelAssignsToProcess", GlobalId=ifcopenshell.guid.new(),
                OwnerHistory=owner.create_owner_history(model),
                RelatedObjects=new, RelatingProcess=task)


def link_outputs(model, pairs) -> None:
    """Link tasks to the elements they output (#60): one
    IfcRelAssignsToProduct per element, relating every task that builds it.
    What a task takes away is its input instead (`link_inputs`, #182);
    `link_elements` sends each pair the right way.

    `pairs` is (element, task), in the order the links should read. This is
    what `sequence.assign_product` writes, done once per element rather than
    once per pair: the API looks through the task's assignments on every
    call, which is quadratic in a task's elements (one task on 4,000
    elements: 33 s there, well under a second here). An element another
    schedule already links keeps that relationship, with the new tasks
    added to it; a task the relationship already holds is not added twice.
    """
    elements: dict[int, object] = {}
    tasks_of: dict[int, list] = {}
    for el, task in pairs:
        elements[el.id()] = el
        tasks_of.setdefault(el.id(), []).append(task)
    for eid, tasks in tasks_of.items():
        el = elements[eid]
        rel = next(iter(el.ReferencedBy or ()), None)
        have = list(rel.RelatedObjects) if rel else []
        held = {o.id() for o in have}
        new = []
        for task in tasks:
            if task.id() not in held:
                held.add(task.id())
                new.append(task)
        if not new:
            continue
        if rel:
            rel.RelatedObjects = have + new
            owner.update_owner_history(model, element=rel)
        else:
            model.create_entity(
                "IfcRelAssignsToProduct", GlobalId=ifcopenshell.guid.new(),
                OwnerHistory=owner.create_owner_history(model),
                RelatedObjects=new, RelatingProduct=el)


def _derived_from(model) -> dict:
    """source GlobalId -> [(element, ObjectType)] of each element derived
    from an earthwork: its BIMForge_Terrain DerivedFrom (earthwork_grades)."""
    import ifcopenshell.util.element as ue
    out: dict = {}
    for el in model.by_type("IfcGeographicElement"):
        gid = ue.get_pset(el, "BIMForge_Terrain", "DerivedFrom")
        if gid:
            out.setdefault(gid, []).append((el, el.ObjectType or ""))
    return out


def link_derived(model, pairs) -> list:
    """Link what is derived from an earthwork to the tasks of its source
    (G.10h), and return the (element, task) pairs linked.

    `pairs` is (element, task) as `link_elements` takes them. For each
    source element in them: its grades are the task's outputs (the task
    that digs the pit makes the excavation grade; the one that places the
    fill makes the backfill grade) and its EXCAVATEDMATERIAL the task's
    input (the dig takes it away). For each fill placed back into a cut
    (`fills`), the cut's EXCAVATIONGRADE is an input of the fill's task: the
    backfill covers it.
    """
    from bimforge.bim.fills import fill_pairs
    from bimforge.terrain.attach import EXCAVATED_MATERIAL, SURFACE_ROLES
    by_source = _derived_from(model)
    if not by_source:
        return []
    cut_of = {fill.id(): cut for cut, fill in fill_pairs(model)}
    outputs, inputs = [], []
    for el, task in pairs:
        for d, kind in by_source.get(el.GlobalId, ()):
            (inputs if kind == EXCAVATED_MATERIAL else outputs).append(
                (d, task))
        cut = cut_of.get(el.id())
        for d, kind in by_source.get(cut.GlobalId, ()) if cut else ():
            if kind == SURFACE_ROLES["excavation"]:
                inputs.append((d, task))
    link_outputs(model, outputs)
    link_inputs(model, inputs)
    return outputs + inputs


def embed_schedule(model, sched: CanonicalSchedule, *,
                   schedule_name: str | None = None,
                   schedule_type: str | None = None) -> EmbedReport:
    """Author `sched` into the open IFC `model` in place; return an EmbedReport.

    The model is mutated (caller writes it). Re-running with the same name
    replaces the prior schedule, its tasks' input and output links with it
    (`sequence.remove_task` drops both). Nothing is dropped silently: task codes
    that match no element, and elements no task claims, are both
    reported. The IfcWorkSchedule's PredefinedType (#37) is
    `schedule_type`, else the schedule's own, else PLANNED: a bid-time
    schedule is a plan, and NOTDEFINED tells a consumer nothing.
    """
    sched.validate()
    name = schedule_name or sched.name or "Schedule"
    ws_type = check_schedule_type(schedule_type or sched.schedule_type
                                  or "PLANNED")
    start_time, start_from = _schedule_start(sched)
    _remove_schedule_named(model, name)
    ws = sq.add_work_schedule(model, name=name, predefined_type=ws_type,
                              start_time=start_time)
    # CreationDate is mandatory and ifcopenshell stamps it with now(); the
    # schedule's own start keeps the file the same run to run
    ws.CreationDate = ws.StartTime
    stable_ids.assign(model, ws, f"work-schedule/{name}")
    project_cal = _add_calendar(model, sched, f"{name} calendar")

    # classification-code -> elements (code join), plus the full element set
    # for the name-regex / IFC-class matchers (slice 5)
    code_index: dict[str, list] = defaultdict(list)
    all_elements = list(model.by_type("IfcElement"))
    for el in all_elements:
        # every classification participates (issue #106): a furnish-and-drive
        # pile belongs to BOTH codes' tasks; same-code duplicates count once
        seen: set[str] = set()
        for cls in classifications_of(el):
            if cls["code"] and cls["code"] not in seen:
                seen.add(cls["code"])
                code_index[cls["code"]].append(el)

    # precompile task name regexes up front — a bad pattern fails loud
    import re
    name_res: dict[str, "re.Pattern"] = {}
    filter_res: dict[str, "re.Pattern"] = {}
    for t in sched.tasks:
        for label, pattern, store in (("name_re", t.match_name_re, name_res),
                                      ("filter_re", t.filter_name_re, filter_res)):
            if pattern:
                try:
                    store[t.id] = re.compile(pattern)
                except re.error as exc:
                    raise ValueError(f"task {t.id}: invalid {label} "
                                     f"{pattern!r}: {exc}")

    report = EmbedReport(schedule_name=name, start_time=start_time,
                         start_from=start_from, schedule_type=ws_type)

    # tasks, parents before children (shallower WBS first)
    def depth(t):
        return len(t.wbs.split(".")) if t.wbs else 0

    task_by_id: dict[str, object] = {}
    task_by_wbs: dict[str, object] = {}
    roots: list = []                     # on the project calendar
    for t in sorted(sched.tasks, key=depth):
        parent = None
        if t.wbs and "." in t.wbs:
            parent = task_by_wbs.get(t.wbs.rsplit(".", 1)[0])
        predefined, object_type = _task_type(model, t.task_type)
        ent = sq.add_task(model, work_schedule=(None if parent else ws),
                          parent_task=parent, name=t.name,
                          description=t.notes or None,
                          identification=t.wbs or t.id,
                          predefined_type=predefined)
        if object_type:
            ent.ObjectType = object_type
        # an id a consumer read back (write-back) wins over the key (#74)
        if t.global_id:
            _set_global_id(model, ent, t.global_id, t.id)
        else:
            stable_ids.assign(model, ent, f"task/{name}/{t.id}")
        ps = pset_api.add_pset(model, product=ent, name=TASK_PSET)
        # the task map's selectors and filters ride along (#365), so
        # schedule_read hands back the join rule, not only its result
        selectors = {"MatchNameRe": t.match_name_re,
                     "MatchIfcClass": t.match_ifc_class,
                     "FilterNameRe": t.filter_name_re,
                     "FilterIfcClass": t.filter_ifc_class}
        pset_api.edit_pset(model, pset=ps, properties={
            "TaskId": t.id, **({"Wbs": t.wbs} if t.wbs else {}),
            **{k: v for k, v in selectors.items() if v}})
        task_by_id[t.id] = ent
        if t.wbs:
            task_by_wbs[t.wbs] = ent
        if parent is None and t.calendar is None:
            roots.append(ent)
        report.tasks += 1
        if t.is_milestone:
            sq.edit_task(model, ent, attributes={"IsMilestone": True})

    # the project calendar controls the root tasks, which their subtasks
    # inherit (IFC: a task without a calendar works to its parent's). A
    # root on a named calendar has that one instead: one calendar a task.
    if roots:
        ctl.assign_control(model, relating_control=project_cal,
                           related_objects=roots)
    # named task calendars, each assigned to the tasks that work to it
    for key, cal_spec in sched.calendars.items():
        cal = _add_calendar(model, cal_spec, f"{name} calendar{CALENDAR_SEP}{key}")
        users = [task_by_id[t.id] for t in sched.tasks if t.calendar == key]
        if users:
            ctl.assign_control(model, relating_control=cal,
                               related_objects=users)
        report.calendars += 1
    report.bid_item_links = _bid_item_refs(model, sched, task_by_id)

    # sequences (dependencies) — predecessor -> this task, with lag
    for t in sched.tasks:
        for dep in t.dependencies:
            rel = sq.assign_sequence(
                model, relating_process=task_by_id[dep.predecessor],
                related_process=task_by_id[t.id],
                sequence_type=SEQ_TYPE[dep.type])
            report.sequences += 1
            if dep.lag_ratio is not None:
                # a fraction of the predecessor's duration (#224): an
                # IfcRatioMeasure, never converted to days
                rel.TimeLag = model.create_entity(
                    "IfcLagTime", DurationType="WORKTIME",
                    LagValue=model.create_entity("IfcRatioMeasure",
                                                 float(dep.lag_ratio)))
            elif dep.lag_days:
                # ISO-8601 duration; :g keeps a fractional day (P1.5D) and
                # drops the trailing .0 on whole days (P2D) — never truncate.
                # A negative lag (a lead) carries its sign in front: -P1.5D.
                sign = "-" if dep.lag_days < 0 else ""
                sq.assign_lag_time(model, rel,
                                   lag_value=f"{sign}P{abs(dep.lag_days):g}D",
                                   duration_type="WORKTIME")

    # task times: write ScheduleStart/Finish as raw IfcDateTime attributes,
    # NOT via sq.edit_task_time. That api wrapper cascades — it recomputes a
    # task's start from its predecessors' finish (keeping only the duration),
    # which silently overwrites the source schedule's own computed dates once
    # any IfcRelSequence exists. The source (P6/gw/MSP) already resolved the
    # CPM; we embed those dates verbatim.
    # The dates are whole working days: a task starts at the start of its
    # first day and finishes at the end of its last (C.4), so a one-day
    # task (start == finish) is a day long, not zero. A milestone on one
    # date has no length, so it finishes when it starts. Readers take the
    # date part ([:10]), so the dates read back unchanged.
    for t in sched.tasks:
        start, finish = _iso_date(t.start), _iso_date(t.finish)
        act_start, act_finish = (_iso_date(t.actual_start),
                                 _iso_date(t.actual_finish))
        if not (start or finish or act_start or act_finish
                or t.duration_days is not None):
            continue
        ent = task_by_id[t.id]
        tt = ent.TaskTime or sq.add_task_time(model, ent)
        if start:
            tt.ScheduleStart = f"{start.isoformat()}T{DAY_START}"
        if finish:
            end = (DAY_START if t.is_milestone and finish == start
                   else DAY_FINISH)
            tt.ScheduleFinish = f"{finish.isoformat()}T{end}"
        # what really happened (C.4), on the same working day
        if act_start:
            tt.ActualStart = f"{act_start.isoformat()}T{DAY_START}"
        if act_finish:
            end = (DAY_START if t.is_milestone and act_finish == act_start
                   else DAY_FINISH)
            tt.ActualFinish = f"{act_finish.isoformat()}T{end}"
        if t.duration_days is not None:
            # work days, as the lag is (:g keeps P1.5D, drops P2.0D)
            tt.ScheduleDuration = f"P{t.duration_days:g}D"
            tt.DurationType = "WORKTIME"
        if start and finish:
            report.tasks_timed += 1

    # product assignment: code join (narrowed by the task's filters, #365)
    # OR name-regex OR IFC class (slice 5)
    assigned: set = set()
    pairs: list = []                 # (element, task), in link order
    missing_codes: set = set()
    missing_selectors: list = []
    for t in sched.tasks:
        els: list = []
        for code in t.bid_item_codes:
            hit = code_index.get(code)
            if hit:
                els += hit
            else:
                missing_codes.add(code)
        # AND mode (#365): filter_re / filter_ifc_class narrow the code
        # join — an element stays only when it matches every filter. The
        # OR selectors below are added afterwards, unfiltered.
        frx = filter_res.get(t.id)
        fklass = t.filter_ifc_class or None
        if (frx or fklass) and els:
            kept = [el for el in els
                    if (not frx or (el.Name and frx.search(el.Name)))
                    and (not fklass or el.is_a(fklass))]
            if not kept:
                parts = ([f"filter_re={t.filter_name_re!r}"] if frx else []) + \
                        ([f"filter_ifc_class={t.filter_ifc_class!r}"] if fklass else [])
                missing_selectors.append(
                    f"{t.name or t.id}: {', '.join(parts)} kept none of the "
                    f"{len({e.id() for e in els})} code-joined element(s)")
            els = kept
        rx = name_res.get(t.id)
        klass = t.match_ifc_class or None
        # a selector matches when EITHER the name regex OR the IFC class hits
        # (docstring: "any of the three matchers assigns"). is_a(str) is
        # subtype-aware and case-insensitive, so IfcWall catches
        # IfcWallStandardCase et al. — an exact entity check would miss them.
        if rx or klass:
            selector_hits = [
                el for el in all_elements
                if (rx and el.Name and rx.search(el.Name))
                or (klass and el.is_a(klass))]
            els += selector_hits
            if not selector_hits:
                parts = ([f"name_re={t.match_name_re!r}"] if rx else []) + \
                        ([f"ifc_class={t.match_ifc_class!r}"] if klass else [])
                missing_selectors.append(f"{t.name or t.id}: {', '.join(parts)}")
        seen: set = set()
        for el in els:                       # dedupe within the task
            if el.id() in seen:
                continue
            seen.add(el.id())
            # built: the task's output (#60); taken away: its input (#182)
            pairs.append((el, task_by_id[t.id]))
            report.assignments += 1
            assigned.add(el.id())
    report.input_assignments = link_elements(model, pairs)
    derived = link_derived(model, pairs)
    report.derived_assignments = len(derived)
    for el, _ in derived:
        assigned.add(el.id())
    report.assigned_elements = len(assigned)
    report.codes_without_elements = sorted(missing_codes)
    report.selectors_without_elements = missing_selectors
    # every element no task claims (code-less models schedule by name/class,
    # so "unscheduled" spans all elements, not only classified ones)
    report.unscheduled_elements = sorted(
        (el.Name or el.is_a()) for el in all_elements if el.id() not in assigned)
    stable_ids.key_relationships(model)
    return report

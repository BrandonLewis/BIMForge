# What a 4D task builds and takes away

`est-bim schedule` links each task of a schedule to the elements it works
on, and every task has two kinds of link: its **outputs**, what it builds,
and its **inputs**, what it takes away. A 4D view needs both. This page says
how each is written, which tasks get which, and how our readers play them.

## Outputs: what a task builds

An output is an `IfcRelAssignsToProduct`: the element is the relating
product and the task is among the related objects. One relationship per
element holds every task that builds it.

Under a CONSTRUCTION, INSTALLATION or NOTDEFINED task, or one with no type,
an output **appears at the task's ScheduleStart and stays**. An element
several such tasks build appears at the earliest of them. Under a
DEMOLITION, DISMANTLE, DISPOSAL or REMOVAL task an output disappears at the
task's start instead, which is how a cut or fill linked to a removal reads.

## Inputs: what a task takes away

An input is an `IfcRelAssignsToProcess`: the task is the relating process
and the elements are the related objects. One relationship per task holds
every element it takes away.

A task takes its elements as inputs when its PredefinedType is DEMOLITION,
DISMANTLE, DISPOSAL or REMOVAL, or when it is USERDEFINED with one of those
as its ObjectType (`schedule4d.takes_away`, `REMOVAL_TYPES`). Every other
task takes them as outputs. An `IfcEarthworksCut` or `IfcEarthworksFill` is
the work done, so it is an output under any task, a removal included.

An input **disappears at the task's ScheduleStart**. A task that links only
inputs is read by its type alone, as every link was read before outputs were
written: its elements appear under a constructive task and disappear under a
removal one. An element several tasks take away disappears at the earliest
of them.

## Crews are not inputs

`est-bim cost5d` and `est-bim estimate-model` relate a task's crew, a labor
resource, to the task with an `IfcRelAssignsToProcess` too
(`cost5d.assign_crew`). That relationship is
the crew's. The schedule never adds an element to it, and a crew never
joins a task's element inputs (`schedule4d._element_inputs`). A reader takes
only the products from a task's process relationships, so a crew never
moves on the 4D timeline.

## A worked example: dig, then backfill

What is derived from an earthwork follows the task of its source (G.10h,
`schedule4d.link_derived`). With the terrain's `source: earthwork` entry and
`material` among its roles, a structure excavation has an
EXCAVATIONGRADE (the pit's bottom and sides) and an EXCAVATEDMATERIAL (the
ground the dig takes away), and its backfill has a BACKFILLGRADE (the
fill's top as placed).

Put the dig on a CONSTRUCTION task, say starting 2027-05-03, matched to the
`IfcEarthworksCut`, and the backfill on another, starting 2027-06-14,
matched to the `IfcEarthworksFill` that fills it. The links are:

| Element | Dig task (2027-05-03) | Backfill task (2027-06-14) |
| --- | --- | --- |
| IfcEarthworksCut | output | |
| EXCAVATIONGRADE | output | input |
| EXCAVATEDMATERIAL | input | |
| IfcEarthworksFill | | output |
| BACKFILLGRADE | | output |

So a viewer shows:
- until 2027-05-03, the ground as it stands (the EXCAVATEDMATERIAL);
- from 2027-05-03, the open pit, its grade in place of the ground;
- from 2027-06-14, the backfill and its top, with the pit's grade gone.

The excavation grade is an input of the backfill task because the backfill
is placed in its cut (`bimforge.bim.fills`), so the grade lasts only while
the pit is open.

## How our readers play it

`schedule_state.element_spans` reads every dated task's links into one span
per element: the day it appears and the day it disappears.
- `est-bim kml --schedule` uses it for each placemark's TimeSpan.
- The web dashboard uses it for its 4D dates.
- `est-bim ifc2gis` uses it for each feature's dates.

An element stands at the end of a day if it has appeared by then and not
yet disappeared. An element no task links stands for the whole schedule: the
existing ground, an existing utility, or a bridge until its removal task. A
task of another type (OPERATION, LOGISTIC and the like) or with no start date
moves nothing.

A reader that plays outputs only gets the builds right but takes nothing
away. In the example above it shows the EXCAVATEDMATERIAL for the whole
schedule: the ground stays over the open pit and the backfill. Likewise
every element a demolition takes away stays standing after its removal, and
the pit's grade shows under the backfill. Read the inputs as well.

## Quantities follow constructive tasks only

`est-bim schedule-read --takeoff-map MAP --takeoff-out FILE` splits each
takeoff row across the tasks that claim it. Only a constructive task claims
an element's quantity: type CONSTRUCTION, INSTALLATION, NOTDEFINED or none
(`schedule_read.CONSTRUCTIVE_TYPES`). Links in either direction count. A
demolition or removal task never claims the quantity of what it takes away.
An element two constructive tasks link goes to the earlier-starting one,
with a warning. What no task claims is reported as unassigned.

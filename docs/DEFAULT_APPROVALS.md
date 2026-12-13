# OpenG2P default approvals

Farmer uses the published native Farmer example configuration under OAN's own
`.default` policy keys: two sequential AWE stages with `on_empty=block`. Since
28 October 2026 each stage is completed by one decision (`mode=any-n`,
`mode_value=1`) from either the named officer or `admin`: stage 1 lists
`alex.carter` and `admin`, stage 2 lists `nina.patel` and `admin`. Native
self/repeat restrictions stay `false`, so `admin` may decide both stages. The
same shape is seeded in the Crop Sown and Livestock registries, including their
Farmer-reference policies, so every registry approves the same way.

The restored database contains extra rules on the old native policy keys;
ordinary insert-only seeding would retain them. OAN therefore publishes the
default stages under the `.default` keys and resets the four stable
future-request binding IDs. Old policies/rules and pending tasks remain.
The seed image replaces only the three example-policy SQL files with OAN's
default metadata; native callback registration and seeding machinery remain.

Databases seeded before 28 October hold the eight `.default` stages with
`mode=all`. `50_either_officer_or_admin.sql` moves exactly those stages, by
id, to `any-n`/1 in place and adds the `admin` rules through the ordinary
insert-only rule file; policy keys, stage ids, rule ids and bindings do not
change, and the statement is a no-op once applied. Open tasks keep their
policy.

No geographic AWE service, upstream source, user/role grant, existing
request/task or decision is changed. Domain and Farmer-reference dependency
approvals in the receiving registries remain separate; this does not enable
automatic approval. The source check (`test/unit/test_default_approvals.py`)
verifies the configuration directly.

## Staff portal roles approve

A role on the staff portal client grants nothing in the approval workflow engine by
itself. AWE gives a stage's tasks only to the users its approver rules resolve, and
the staff portal shows **Approve** and **Reject** only on a task assigned to the
signed-in user. With only the named-officer rules above, a user given Data
Supervisor (or Intake Validator, or Data Validator) on
`farmer-registry-staff-portal` was never assigned a task and saw no buttons.

`awe_meta_data/70_staff_role_approvers.sql` adds AWE `role` rules
(`{"role": "<role>", "client": "farmer-registry-staff-portal"}`) following the
OpenG2P registry roles: the validator verifies, the Data Supervisor approves the
verified record.

| Policy | Stage 1 | Stage 2 |
| --- | --- | --- |
| `registry.change_request.farmer.default`, `registry.change_request.household.default` | Data Validator | Data Supervisor |
| `registry.intake_form.farmer.default`, `registry.intake_form.household.default` | Intake Validator | Data Supervisor |

AWE looks up the role's holders through Keycloak when the stage starts, with its
`awe-admin-resolver` service account (the OpenG2P AWE chart grants it `view-users`
and `view-clients`). The named officer and `admin` rules stay, and a stage still
completes on one decision. Giving a person the role is therefore enough. Tasks
already open keep the approvers they were given when their stage started. A user
who holds only Data Supervisor sees the buttons once stage 1 is decided; a user
who also holds the stage 1 role can decide both stages.

## No approval outside a task

Core also exposes two staff calls that apply a change on one user's say-so,
without an approval task: `/intake-form-data/approve_intake_form_submission`
(`intakeSubmission:approve`, held by Intake Validator and Technical
Administrator) and `/change-requests/approve_change_request` plus
`/change-requests/approve_change_request_for_core_data`
(`changeRequest:approve`, held by Technical Administrator). The role catalog
is registered by the platform chart and is not changed here, so
`direct_approval.py` (in the OAN package) refuses both service calls for every caller, `admin`
included. Decisions made in an approval task are unaffected: the workflow
engine's signed decision reaches `approve_submission_with_session` and
`approve_change_request_from_awe_webhook`, which the guard does not touch.
`reject` calls and the verification calls stay available.

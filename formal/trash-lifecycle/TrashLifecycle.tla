---------------------------- MODULE TrashLifecycle ----------------------------
(***************************************************************************
 * Soft-delete / restore lifecycle for one planner row shared by the bot
 * trash helpers and the UI trash routes.
 *
 * Code mapped to actions (SQLite BEGIN IMMEDIATE => each action is atomic):
 *   BotDelete / BotRestore
 *     -> backend/bot_api.py::_change_trash
 *        (delete_* / restore_* for todo, meal, workout, inbody, diary)
 *   UiSoftDelete
 *     -> backend/state_store.py::_save_rows soft_delete branch
 *        (UI DELETE that removes the row from the after-state)
 *   UiRestore
 *     -> backend/main.py::restore_trash
 *        (POST /api/trash/{type}/{id}/restore — no If-Match)
 *   BotRefresh
 *     -> bot re-reads the row (GET) and stores the current ETag version
 *
 * Out of scope here: Idempotency-Key replay, put_diary / put_weekly_note
 * silent restore paths, permanent delete, tags/routines archive.
 ***************************************************************************)

EXTENDS Naturals, TLC

CONSTANTS MaxVersion
ASSUME MaxVersion \in Nat /\ MaxVersion >= 3

Actions == {"BotDelete", "BotRestore", "BotRefresh", "UiSoftDelete", "UiRestore", "Stutter"}

VARIABLES
  deleted,       \* TRUE iff row.deleted_at is not None
  version,       \* row.version
  botEtag,       \* version the bot last observed (If-Match payload)
  successfulOps, \* count of transitions that actually flipped deleted
  lastAction,    \* which Next disjunct just ran (for stale-bot invariant)
  prevDeleted,   \* history: deleted before lastAction
  prevVersion,   \* history: version before lastAction
  prevBotEtag    \* history: botEtag before lastAction

vars == <<deleted, version, botEtag, successfulOps, lastAction,
          prevDeleted, prevVersion, prevBotEtag>>

TypeOK ==
  /\ deleted \in BOOLEAN
  /\ version \in 1..MaxVersion
  /\ botEtag \in 1..MaxVersion
  /\ successfulOps \in 0..MaxVersion
  /\ lastAction \in Actions
  /\ prevDeleted \in BOOLEAN
  /\ prevVersion \in 1..MaxVersion
  /\ prevBotEtag \in 1..MaxVersion

Remember ==
  /\ prevDeleted' = deleted
  /\ prevVersion' = version
  /\ prevBotEtag' = botEtag

Init ==
  /\ deleted = FALSE
  /\ version = 1
  /\ botEtag = 1
  /\ successfulOps = 0
  /\ lastAction = "Stutter"
  /\ prevDeleted = FALSE
  /\ prevVersion = 1
  /\ prevBotEtag = 1

CanBump == version < MaxVersion

-----------------------------------------------------------------------------
\* backend/bot_api.py::_change_trash(..., restore=FALSE)
\* Missing If-Match (428) omitted; stale vs current ETag is the ordering hazard.

BotDelete ==
  /\ lastAction' = "BotDelete"
  /\ Remember
  /\ \/ /\ botEtag # version          \* 412 VERSION_CONFLICT — no mutation
        /\ UNCHANGED <<deleted, version, botEtag, successfulOps>>
     \/ /\ botEtag = version
        /\ deleted = TRUE             \* already trashed: 200 no-op
        /\ UNCHANGED <<deleted, version, botEtag, successfulOps>>
     \/ /\ botEtag = version
        /\ deleted = FALSE
        /\ CanBump
        /\ deleted' = TRUE
        /\ version' = version + 1
        /\ botEtag' = version + 1     \* response ETag
        /\ successfulOps' = successfulOps + 1

\* backend/bot_api.py::_change_trash(..., restore=TRUE)

BotRestore ==
  /\ lastAction' = "BotRestore"
  /\ Remember
  /\ \/ /\ botEtag # version          \* 412 — no mutation
        /\ UNCHANGED <<deleted, version, botEtag, successfulOps>>
     \/ /\ botEtag = version
        /\ deleted = FALSE            \* already active: 200 no-op
        /\ UNCHANGED <<deleted, version, botEtag, successfulOps>>
     \/ /\ botEtag = version
        /\ deleted = TRUE
        /\ CanBump
        /\ deleted' = FALSE
        /\ version' = version + 1
        /\ botEtag' = version + 1
        /\ successfulOps' = successfulOps + 1

\* Bot GET that refreshes the held ETag.

BotRefresh ==
  /\ lastAction' = "BotRefresh"
  /\ Remember
  /\ botEtag' = version
  /\ UNCHANGED <<deleted, version, successfulOps>>

-----------------------------------------------------------------------------
\* UI soft-delete after the version guard + in-transaction recheck succeed.
\* Stale UI deletes never reach _save_rows in the covered code.

UiSoftDelete ==
  /\ lastAction' = "UiSoftDelete"
  /\ Remember
  /\ deleted = FALSE
  /\ CanBump
  /\ deleted' = TRUE
  /\ version' = version + 1
  /\ successfulOps' = successfulOps + 1
  /\ UNCHANGED botEtag

\* backend/main.py::restore_trash — no If-Match.

UiRestore ==
  /\ lastAction' = "UiRestore"
  /\ Remember
  /\ \/ /\ deleted = TRUE
        /\ CanBump
        /\ deleted' = FALSE
        /\ version' = version + 1
        /\ successfulOps' = successfulOps + 1
        /\ UNCHANGED botEtag
     \/ /\ deleted = FALSE            \* already active: {"ok": true} no bump
        /\ UNCHANGED <<deleted, version, botEtag, successfulOps>>

-----------------------------------------------------------------------------

Next ==
  \/ BotDelete
  \/ BotRestore
  \/ BotRefresh
  \/ UiSoftDelete
  \/ UiRestore

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------

InActiveList == deleted = FALSE
InTrashList  == deleted = TRUE

\* Default active lists and GET /api/trash always agree with deleted_at.
ViewConsistent ==
  /\ InActiveList <=> ~deleted
  /\ InTrashList  <=> deleted

\* Every real trash/active flip bumps version by exactly one; no-ops and 412s do not.
VersionTracksFlips ==
  version = 1 + successfulOps

\* A bot delete/restore that saw a stale ETag must leave deleted_at and version alone.
\* (Maps to _require_match 412 before any deleted_at / version write in _change_trash.)
StaleBotNeverMutates ==
  (lastAction \in {"BotDelete", "BotRestore"} /\ prevBotEtag # prevVersion)
    => (deleted = prevDeleted /\ version = prevVersion)

Safety ==
  /\ TypeOK
  /\ ViewConsistent
  /\ VersionTracksFlips
  /\ StaleBotNeverMutates

THEOREM Spec => []Safety

=============================================================================
)

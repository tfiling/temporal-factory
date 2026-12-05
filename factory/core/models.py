from dataclasses import dataclass, field
from datetime import timedelta
from enum import Enum

ORCHESTRATION_QUEUE = "factory-orchestration"
AGENTS_QUEUE = "factory-agents"
GIT_QUEUE = "factory-git"
CHECKS_CAP = timedelta(minutes=30)  # longest checks run: the gate timeout and a builder checks run's cap


class Stage(str, Enum):
    """Job stage. A str enum, so it serializes as a plain string."""
    STARTING = "starting"
    INTAKE = "intake"
    NEEDS_INFO = "needs-info"
    SPEC = "spec"
    BUILD = "build"
    GATE = "gate"
    REVIEW = "review"
    APPROVE = "approve"
    MERGING = "merging"
    NEEDS_HUMAN = "needs-human"
    MERGED = "merged"
    REJECTED = "rejected"
    FAILED = "failed"  # only sent via notify, never stored in a flow's stage
    RESUMING = "resuming"  # set by FactoryQueueWorkflow only
    CHECKS = "checks"  # CI dry run: running the gate on the base branch
    PASSED = "passed"  # CI dry run: terminal
    CHECKS_FAILED = "checks-failed"  # CI dry run: terminal
    HANDED_OFF = "handed-off"  # terminal: the issue moved to another flow


class LabelKind(str, Enum):
    """A key of config `labels`."""
    QUEUE = "queue"
    NEEDS_INFO = "needs_info"
    NEEDS_HUMAN = "needs_human"


class FlowName(str, Enum):
    """A key of config `flows` and of workflows/registry.py `FLOWS`."""
    IMPLEMENT = "implement"
    CI_DRY_RUN = "ci-dry-run"
    QUICK_FIX = "quick-fix"


@dataclass
class Job:
    id: str
    issue: int  # 0 when the flow has no issue (CI dry run)
    title: str
    dir: str
    repo: str
    worktree: str
    branch: str
    base: str
    flow: FlowName
    max_rounds: int = 3
    issue_ref: str = ""  # #12 | BAR-12; empty when the flow has no issue (CI dry run)


@dataclass
class SetupArgs:
    issue: int
    flow: FlowName


@dataclass
class DryRunInput:
    base: str | None = None  # default: config base_branch
    key: str = ""  # job folder suffix; the workflow sets it from its start time when empty


@dataclass
class AgentRequest:
    job: Job
    role: str  # a prompt name: intake, builder, quick-fix-builder, reviewer-<lens>, ...
    message: str
    round: int = 1
    session_id: str | None = None
    model: str | None = None  # model alias override (reviewers: from routing)


@dataclass
class ReviewResult:
    lens: str
    verdict: str  # PASS | CHANGES
    cost_usd: float


@dataclass
class AgentResult:
    session_id: str | None = None
    cost_usd: float = 0.0
    reply: str = ""


@dataclass
class IntakeResult:
    decision: str  # intake: ACCEPT | NEEDS-INFO | REJECT; quick-fix-intake: ACCEPT | HANDOFF
    risk: str
    surfaces: list[str]
    rescoped: bool
    body: str
    agent: AgentResult


@dataclass
class BuildResult:
    status: str  # READY | BLOCKED | TIMEOUT (a checks run passed CHECKS_CAP; blocked holds why)
    blocked: str
    agent: AgentResult


@dataclass
class DecisionResult:
    decision: str  # APPROVE | ESCALATE
    body: str  # everything below the first line of decision.md
    agent: AgentResult


@dataclass
class GateRequest:
    job: Job
    round: int
    merge: bool = False  # after syncing with base: writes merge-checks.md


@dataclass
class MergeRequest:
    job: Job
    pr: int
    round: int


@dataclass
class MergeResult:
    merged: bool
    detail: str = ""


@dataclass
class EscalateArgs:
    job: Job
    why: str
    pr: int | None = None
    write_decision: bool = True  # False when the approver already wrote decision.md


@dataclass
class TextArgs:
    job: Job
    text: str
    pr: int | None = None


@dataclass
class GateResult:
    verdict: str  # PASS | FAIL
    commit: str
    exit_code: int
    protected: list[str]


@dataclass
class PrInfo:
    number: int
    url: str


@dataclass
class QueueIssue:
    number: int
    needs_info: bool  # labeled factory:needs-info
    replied: bool  # the author or operator commented after the factory's last comment
    key: str  # the issue's part of the workflow id: `12` on GitHub, `BAR-12` on Linear
    flow: FlowName  # picked from the issue's labels (config `flows`)


@dataclass
class QueueSnapshot:
    issues: list[QueueIssue]
    concurrency: int


@dataclass
class JobState:
    """Sent by a flow to the queue whenever it starts waiting, resumes or ends."""
    issue: int
    stage: Stage
    workflow_id: str
    cost_usd: float = 0.0


@dataclass
class QueueInput:
    poll_seconds: float = 60.0
    jobs: dict[str, JobState] = field(default_factory=dict)  # by workflow id; carried across continue-as-new


@dataclass
class Comment:
    number: int
    body: str


@dataclass
class LabelChange:
    number: int
    add: list[LabelKind] = field(default_factory=list)
    remove: list[LabelKind] = field(default_factory=list)
    remove_flow_label: FlowName | None = None  # also remove this flow's trigger label (flows.<name>.label)
    add_flow_label: FlowName | None = None  # add this flow's trigger label

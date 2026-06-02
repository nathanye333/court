from enum import Enum


class Difficulty(str, Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class PlayerRole(str, Enum):
    prosecution = "prosecution"
    defense = "defense"


class CalledBy(str, Enum):
    prosecution = "prosecution"
    defense = "defense"


class WitnessRole(str, Enum):
    prosecution_witness = "prosecution_witness"
    defense_witness = "defense_witness"


class MatchStatus(str, Enum):
    created = "created"
    active = "active"
    paused = "paused"
    completed = "completed"
    aborted = "aborted"


class MatchState(str, Enum):
    CREATED = "CREATED"
    CASE_GENERATED = "CASE_GENERATED"
    ARC_ACTIVE = "ARC_ACTIVE"
    TESTIMONY_DELIVERY = "TESTIMONY_DELIVERY"
    CROSS_EXAMINATION = "CROSS_EXAMINATION"
    OBJECT_PENDING = "OBJECT_PENDING"
    PRESS_RESPONSE = "PRESS_RESPONSE"
    ARGUMENT_REVIEW = "ARGUMENT_REVIEW"
    ARC_RESOLVED = "ARC_RESOLVED"
    CONFIDENCE_DEPLETED = "CONFIDENCE_DEPLETED"
    MATCH_COMPLETE = "MATCH_COMPLETE"
    PAUSED = "PAUSED"
    ABORTED = "ABORTED"


class PersonaState(str, Enum):
    calm = "calm"
    nervous = "nervous"
    shaken = "shaken"
    hostile = "hostile"


class ObjectionOutcome(str, Enum):
    sustained = "sustained"
    overruled = "overruled"
    partial = "partial"


class EvidenceLifecycle(str, Enum):
    seeded = "seeded"
    hidden = "hidden"
    revealed = "revealed"
    referenced = "referenced"
    presented_in_objection = "presented_in_objection"
    sustained = "sustained"
    challenged = "challenged"
    adjudicated = "adjudicated"


class JudgeStyle(str, Enum):
    strict = "strict"
    dramatic = "dramatic"
    balanced = "balanced"


class JudgeDecision(str, Enum):
    player_1 = "player_1"
    player_2 = "player_2"
    draw = "draw"
    no_decision = "no_decision"


class ActionType(str, Enum):
    press = "press"
    object = "object"

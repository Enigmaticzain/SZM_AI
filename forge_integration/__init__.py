"""SZM AI <-> SZM Forge engineering-intelligence integration (contract 1.0).

Reference client + fixtures + machine-readable manifest. SZM Forge is not
modified by this package; adoption inside Forge remains that team's review.
"""

from .client import ForgeIntelligenceClient
from .contract import (
    CONTRACT_ID,
    CONTRACT_VERSION,
    ComponentRef,
    ContractResponse,
    DesignProposal,
    EvidenceRef,
    MaterialRef,
    ProjectContext,
    QuantityValue,
    permission_decision,
)

__all__ = [
    "CONTRACT_ID",
    "CONTRACT_VERSION",
    "ComponentRef",
    "ContractResponse",
    "DesignProposal",
    "EvidenceRef",
    "ForgeIntelligenceClient",
    "MaterialRef",
    "ProjectContext",
    "QuantityValue",
    "permission_decision",
]

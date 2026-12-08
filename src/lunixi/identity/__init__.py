"""Identity signals: device and account linking of a browser trace, agent
verification without a browser and agent mandates.

Reach it as ``client.identity()``; see :class:`~lunixi.identity.client.IdentityClient`
(``client.identity().agents``, ``client.identity().agent_mandates``).
"""

from .client import IdentityAgentMandatesClient, IdentityAgentsClient, IdentityClient
from .values import (
    IDENTITY_AGENT_CLASSIFICATIONS,
    IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS,
    IDENTITY_AGENT_MANDATE_CREATE_FIELDS,
    IDENTITY_AGENT_MANDATE_EVIDENCE_STATUSES,
    IDENTITY_AGENT_MANDATE_REASON_CODES,
    IDENTITY_AGENT_MANDATE_STATUSES,
    IDENTITY_AGENT_PRODUCT_CONTEXTS,
    IDENTITY_AGENT_SURFACES,
    IDENTITY_AGENT_VERIFY_FIELDS,
    IDENTITY_ANALYZE_FIELDS,
    IDENTITY_ROUTES,
    IdentityAgentErrorCode,
    identity_link_reasons,
    is_identity_device_shared,
)

__all__ = [
    "IdentityClient",
    "IdentityAgentsClient",
    "IdentityAgentMandatesClient",
    "IDENTITY_ANALYZE_FIELDS",
    "IDENTITY_AGENT_VERIFY_FIELDS",
    "IDENTITY_AGENT_MANDATE_CREATE_FIELDS",
    "IDENTITY_AGENT_SURFACES",
    "IDENTITY_AGENT_PRODUCT_CONTEXTS",
    "IDENTITY_AGENT_CLASSIFICATIONS",
    "IDENTITY_AGENT_MANDATE_EVIDENCE_STATUSES",
    "IDENTITY_AGENT_MANDATE_STATUSES",
    "IDENTITY_AGENT_MANDATE_REASON_CODES",
    "IDENTITY_AGENT_CONSUMPTION_SKIP_REASONS",
    "IdentityAgentErrorCode",
    "IDENTITY_ROUTES",
    "is_identity_device_shared",
    "identity_link_reasons",
]

"""Agent history request validation."""

from marshmallow import Schema, fields, validate

from app.modules.agents.history import ACTIONS, AGENT_NAMES, STATUSES


class ExecutionQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1, max=100000))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))
    agent_name = fields.String(validate=validate.OneOf(sorted(AGENT_NAMES)))
    status = fields.String(validate=validate.OneOf(STATUSES))
    action = fields.String(validate=validate.OneOf(sorted(ACTIONS)))

"""Narrow runtime facade; callers carry operation references, never self-approval."""
from .budget_repository import BudgetRepository


class BudgetRuntime:
    def __init__(self, connection, authority=None):
        self.repository = BudgetRepository(connection)
        self.authority = authority

    def execute(self, operation):
        return self.repository.execute(operation, self.authority)

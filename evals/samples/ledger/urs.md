---
doc_type: urs
system_name: Ledger
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — Ledger

## 2. Purpose and Scope
Ledger is a personal expense tracker: record what you spent, see the total, and narrow it down by category.

Out of scope: bank connections, budgets and alerts, multiple currencies.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user record an expense with an amount, a category (food, travel, supplies or other), a date and an optional note. | Must |
| UR-002 | The system shall list expenses newest first and show the total amount of the expenses listed. | Must |
| UR-003 | The system shall let a user filter expenses by category, with the total reflecting the filter. | Must |
| UR-004 | The system shall let a user edit or delete an expense. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Validation | Amounts must be positive and bounded. | An amount of 0 or less, or more than 10,000, is rejected with a clear error message. |
| NFR-002 | Validation | Only the four categories are accepted. | Any other category is rejected with a clear error message. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Expense |  | One amount spent, with a category, a date and an optional note. |

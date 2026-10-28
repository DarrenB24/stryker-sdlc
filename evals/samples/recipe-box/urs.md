---
doc_type: urs
system_name: Recipe Box
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — Recipe Box

## 2. Purpose and Scope
Recipe Box keeps a household's recipes: add them, find one by an ingredient you have, and rate the ones you cooked.

Out of scope: meal planning, shopping lists, nutrition information.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user add a recipe with a title, a list of ingredients and a preparation time in minutes. | Must |
| UR-002 | The system shall let a user open a recipe and see its title, ingredients, preparation time and average rating. | Must |
| UR-003 | The system shall let a user search recipes by an ingredient. | Must |
| UR-004 | The system shall let a user rate a recipe from 1 to 5 stars, updating the recipe's average rating. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Validation | Preparation times and ratings must be in range. | A preparation time outside 1-1440 minutes, or a rating outside 1-5, is rejected with a clear error message. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Recipe |  | A dish with a title, ingredients and a preparation time. |

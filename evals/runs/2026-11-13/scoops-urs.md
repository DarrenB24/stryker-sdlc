---
doc_type: urs
system_name: Scoops
system_version: '0.1'
status: draft
---
# User Requirements — Scoops

## 2. Purpose and Scope
Scoops is a website where ice cream lovers browse a shop's flavors and share reviews. It is a reviewing site only: visitors discover flavors and read reviews, and signed-in members rate and review the flavors they have tried. It does NOT sell anything — there is no cart, ordering, payment, pickup or delivery. Staff maintain the flavor catalog and keep reviews appropriate.

## 3. Business Process
A visitor opens Scoops and browses the flavor catalog, opening any flavor to see its description and the reviews and star ratings other members have left. To contribute, a visitor creates an account and signs in, then leaves a star rating and written review on flavors they have tried, and can later edit or remove their own review. Staff add and update flavors and moderate reviews that break the guidelines.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | Visitors can browse a catalog of flavors, each showing its name, description and tags (for example dairy-free, vegan or seasonal). | Must |
| UR-002 | Visitors can open a flavor to see its details, its average star rating and the list of reviews left by members. | Must |
| UR-003 | Visitors can search and filter flavors by name, tag and minimum average rating, and sort them by rating or popularity. | Must |
| UR-004 | A visitor can create an account with an email and password and sign in, so their reviews are attributed to them. | Must |
| UR-005 | A signed-in member can write one review per flavor: a star rating from 1 to 5 and optional written text. | Must |
| UR-006 | A member can edit or delete their own review, and only their own. | Must |
| UR-007 | Staff can add a new flavor and edit or remove an existing flavor in the catalog. | Must |
| UR-008 | Staff can moderate reviews by hiding or removing a review that breaks the guidelines. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 |  | Catalog and flavor pages load quickly so browsing feels responsive. | A catalog or flavor page returns within 2 seconds under normal use. |
| NFR-002 |  | Review text is validated and length-limited to keep content manageable. | A review over 2000 characters, or a rating outside 1–5, is rejected with a clear message. |
| NFR-003 |  | Only a review's author or a staff member may change or remove it. | An attempt to edit or remove a review by anyone other than its author or staff is refused. |

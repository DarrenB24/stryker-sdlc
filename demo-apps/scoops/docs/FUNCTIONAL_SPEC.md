# Functional spec: Scoops

Version 1, accepted.

Scoops is a Node.js (built-in modules only) web application where visitors browse a staff-maintained flavor catalog and read reviews, and signed-in members — including staff, who review on the same account — rate and review flavors they have tried. It delivers catalog browsing with search/filter/sort, staff flavor management with cascading review deletion, member review authoring/editing/deletion restricted to the author, and one-way staff moderation (hide or remove) of reviews, each shipped as a vertical slice (data, API, tests) over a JSON file store with email/password session authentication.

## FEAT-01: Account & Authentication

Email/password self-registration and sign-in, server-side sessions, and staff-role determination from a startup allowlist — the vertical slice covering UR-004 and the auth module's constraints (scrypt hashing, HttpOnly cookie, 24-hour expiry).

### FR-001: Visitor creates an account with email and password

Traces to: UR-004

Any visitor may self-register with an email and password. Email must be unique (case-insensitively); password must meet the minimum length (assumed 8 characters, pending confirmation). The password is hashed and salted with scrypt before storage and is never stored or logged in plain text. On success the account is created, its staff status is set from the staff allowlist file read at server startup, and a session is started automatically.

Acceptance criteria:

- Given a visitor provides a valid, unique email and a password meeting the minimum length, when they submit sign-up, then the account is created, its staff status is set from the allowlist, and a session is started.
- Given a visitor provides an email already registered (any case), when they submit sign-up, then the request is rejected with 400 and a clear error message.
- Given a visitor provides a password shorter than the minimum length, when they submit sign-up, then the request is rejected with 400 and a clear error message.
- Given a visitor provides a malformed email, when they submit sign-up, then the request is rejected with 400 and a clear error message.

### FR-002: Account holder signs in with email and password

Traces to: UR-004

A registered account signs in with email and password. On success a new server-side session is created, held in an HttpOnly cookie, expiring 24 hours after creation, and staff status is re-evaluated against the current allowlist. Incorrect credentials are refused without revealing whether the email is registered.

Acceptance criteria:

- Given a registered account, when the holder submits the correct email and password, then a session is created, an HttpOnly session cookie is set, and the session expires 24 hours after creation.
- Given an email that is not registered, when sign-in is submitted, then the request is rejected with 401 and a generic error message.
- Given a registered email with an incorrect password, when sign-in is submitted, then the request is rejected with 401 and the same generic error message (it does not reveal which was wrong).

### FR-003: Account holder signs out

Traces to: UR-004

A signed-in account holder ends their current session.

Acceptance criteria:

- Given a signed-in account holder, when they sign out, then their session is invalidated and the session cookie is cleared.
- Given a subsequent request using the signed-out session's cookie, when made, then it is treated as not signed in.

### FR-004: Staff privilege is granted from a startup allowlist, not an in-app action

Traces to: UR-004

The URS gives self sign-up and a staff role but no in-app way to grant staff. Per the auth module's constraint, staff are the emails listed in a staff allowlist file read at server startup: each account's email is checked against that list at sign-up and at every sign-in, and its isStaff status is set accordingly. There is no in-app action to grant or revoke staff; changing the allowlist file and restarting the server is the only way. If the allowlist file is missing or empty, the server still starts successfully with no staff accounts, and the README states how to configure the file.

Acceptance criteria:

- Given the staff allowlist file lists an email, when an account with that email signs up or signs in, then that account is granted staff privileges for the resulting session.
- Given an email not on the staff allowlist, when that account signs up or signs in, then it is treated as a regular member with no staff privileges.
- Given the staff allowlist file is missing or empty at startup, when the server starts, then it starts successfully with no staff accounts, and the README explains how to configure the allowlist file.
- Given an email is added to or removed from the allowlist file and the server is restarted, when a matching account next signs in, then its staff status reflects the updated list.

## FEAT-02: Flavor Catalog Browsing

Public browsing, detail viewing, search/filter and sort of the flavor catalog — the vertical slice covering UR-001, UR-002, UR-003 and the performance target in NFR-001.

### FR-005: Visitors browse the flavor catalog

Traces to: UR-001, NFR-001

Any visitor, signed in or not, can list the flavor catalog. Each entry shows the flavor's name, description and tags (e.g. dairy-free, vegan, seasonal). No placeholder or sample data is ever shown — the list reflects only what is actually stored. A catalog page returns within 2 seconds under normal use (NFR-001).

Acceptance criteria:

- Given flavors exist in the catalog, when a visitor requests the catalog, then each entry displays its name, description and tags.
- Given no flavors exist, when a visitor requests the catalog, then an empty list is returned with no placeholder content.
- Given normal load, when a visitor requests the catalog, then the response returns within 2 seconds.

### FR-006: Visitor opens a flavor to see details, average rating and reviews

Traces to: UR-002, NFR-001

Any visitor can open a flavor to see its description, its average star rating computed over its visible reviews, and the list of visible reviews, each showing its star rating, written text, and the reviewing account's email address as its public identity (no separate display-name field exists). Reviews hidden by staff are excluded from both the displayed list and the average-rating calculation. A flavor page returns within 2 seconds under normal use (NFR-001).

Acceptance criteria:

- Given a flavor has one or more visible reviews, when a visitor opens it, then the page shows the flavor's description, the average rating across its visible reviews, and each visible review's star rating, text, and the reviewing account's email address.
- Given a flavor has no reviews, when a visitor opens it, then its details are shown with no average rating and an empty review list.
- Given a flavor has a review that staff has hidden, when a visitor opens that flavor, then the hidden review does not appear in the review list and is not counted in the average rating.
- Given a flavor id that does not exist, when a visitor requests it, then 404 is returned.
- Given normal load, when a visitor opens a flavor, then the response returns within 2 seconds.
- Given a flavor has visible reviews rated 4 and 2, when its average rating is computed, then it is shown as 3.

### FR-007: Visitors search and filter flavors

Traces to: UR-003

Visitors can filter the catalog by name (case-insensitive substring match), by tag (case-insensitive match against the flavor's free-form tags), and by minimum average rating (inclusive: average rating ≥ the given threshold). Filters can be combined; a flavor must satisfy all supplied filters to be returned.

Acceptance criteria:

- Given flavors with varying names, when a visitor filters by a name substring, then only matching flavors are returned.
- Given flavors with tags, when a visitor filters by a tag, then only flavors carrying that tag are returned.
- Given flavors with varying average ratings, when a visitor filters by a minimum average rating, then only flavors whose average rating is greater than or equal to that threshold are returned.
- Given name, tag and minimum-rating filters are supplied together, when applied, then only flavors satisfying all of them are returned.
- Given no flavor matches the supplied filters, when applied, then an empty list is returned.

### FR-008: Visitors sort flavors by rating or popularity

Traces to: UR-003

Visitors can sort the catalog by average rating or by popularity, where popularity means the flavor's number of (visible) reviews, as decided for UR-003. Both sorts default to descending (highest first). A flavor with no reviews ranks lowest in either sort rather than causing an error.

Acceptance criteria:

- Given flavors with different average ratings, when a visitor sorts by rating, then flavors are ordered from highest to lowest average rating.
- Given flavors with different numbers of visible reviews, when a visitor sorts by popularity, then flavors are ordered from the most reviews to the fewest, counting only visible reviews.
- Given a flavor has zero reviews, when sorting by rating or popularity, then it ranks lowest rather than causing an error.

## FEAT-03: Flavor Catalog Management

Staff add, edit and remove flavors in the catalog — the vertical slice covering UR-007, with free-form tag entry and cascade-delete of a removed flavor's reviews.

### FR-009: Staff add a new flavor

Traces to: UR-007

A signed-in staff account can add a flavor with a required name, a description, and zero or more free-form tags typed per flavor (no managed tag vocabulary). Non-staff accounts and unauthenticated visitors are refused.

Acceptance criteria:

- Given a signed-in staff account, when they submit a new flavor with a name, description and zero or more free-form tags, then the flavor is created and appears in the catalog.
- Given a visitor who is not signed in, when they attempt to add a flavor, then the request is refused with 401.
- Given a signed-in account without staff privileges, when they attempt to add a flavor, then the request is refused with 403.
- Given a flavor submission missing a name, when submitted, then it is rejected with 400 and a clear error message.

### FR-010: Staff edit an existing flavor

Traces to: UR-007

A signed-in staff account can update an existing flavor's name, description and/or tags. Non-staff accounts and unauthenticated visitors are refused.

Acceptance criteria:

- Given a signed-in staff account, when they edit an existing flavor's name, description or tags, then the catalog reflects the updated values.
- Given a visitor who is not signed in, when they attempt to edit a flavor, then the request is refused with 401.
- Given a signed-in account without staff privileges, when they attempt to edit a flavor, then the request is refused with 403.
- Given an edit targets a flavor id that does not exist, when submitted, then 404 is returned.

### FR-011: Staff remove a flavor, cascading delete of its reviews

Traces to: UR-007

A signed-in staff account can remove a flavor from the catalog. As decided for UR-007, removing a flavor that already has reviews cascades to permanently delete all of those reviews too — there is no block on removal and no orphaned review data left behind. Non-staff accounts and unauthenticated visitors are refused.

Acceptance criteria:

- Given a staff account removes a flavor that has reviews, when the removal is submitted, then the flavor and every one of its reviews are permanently deleted.
- Given a staff account removes a flavor that has no reviews, when submitted, then the flavor is deleted with no further effect.
- Given a visitor who is not signed in, when they attempt to remove a flavor, then the request is refused with 401.
- Given a signed-in account without staff privileges, when they attempt to remove a flavor, then the request is refused with 403.
- Given removal targets a flavor id that does not exist, when submitted, then 404 is returned.

### FR-012: Confirm before deleting a flavor that has reviews

Traces to: UR-007

Deleting a flavor permanently cascades to delete all of its reviews; staff must be warned and confirm before this happens.

Acceptance criteria:

- Given staff selects Delete on a flavor, when the confirmation prompt warns that its reviews will also be permanently deleted, then the flavor and its reviews are removed only if staff confirms.
- Given staff cancels the confirmation prompt, when they do so, then the flavor and its reviews are left unchanged.

## FEAT-04: Member Reviews

Signed-in members, including staff acting on their own account, write, edit and delete reviews of flavors — the vertical slice covering UR-005, UR-006, NFR-002 and NFR-003.

### FR-013: Member writes a review for a flavor

Traces to: UR-005, NFR-002

A signed-in member — including a staff account, which can also review as decided — may write one review per flavor: a star rating from 1 to 5 (required) and optional written text. A rating outside 1-5, or review text over 2000 characters, is rejected with a clear message (NFR-002). If the member already has a review on that flavor, a further submission is rejected with an error directing them to edit their existing review instead of silently overwriting it (as decided).

Acceptance criteria:

- Given a signed-in member who has not reviewed a flavor, when they submit a rating from 1 to 5 with optional text up to 2000 characters, then the review is created and attributed to their account.
- Given a signed-in member submits a rating with no text, when submitted, then the review is created with the rating only, since text is optional.
- Given a rating outside 1-5 (e.g. 0 or 6), when submitted, then the request is rejected with 400 and a clear error message.
- Given review text exceeding 2000 characters, when submitted, then the request is rejected with 400 and a clear error message.
- Given a member who has already reviewed that flavor, when they submit another review for the same flavor, then the request is rejected with 400 and a message directing them to edit their existing review.
- Given a visitor who is not signed in, when they attempt to submit a review, then the request is refused with 401.
- Given a signed-in staff account reviewing a flavor they have not yet reviewed, when they submit a rating and optional text, then the review is created the same as for any other member.
- Given a review submission with no rating provided, when submitted, then the request is rejected with 400 and a clear error message.

### FR-014: Member edits their own review

Traces to: UR-006, NFR-002, NFR-003

Only a review's author may edit it (NFR-003) — not other members, and not staff (staff's moderation power is to hide or remove, not to edit someone else's review). An edit can change the rating and/or text, subject to the same validation as creation (rating 1-5; text up to 2000 characters, rejected over that with a clear message). Editing a review that is currently hidden by staff moderation is allowed, but the edit does not restore it to visible — it remains hidden.

Acceptance criteria:

- Given a member viewing their own review, when they submit a new rating and/or text within the limits, then the review is updated.
- Given an attempt to edit a review by anyone other than its author or a staff account, when submitted, then the request is refused with 403.
- Given a new rating outside 1-5, when submitted as an edit, then it is rejected with 400 and a clear error message.
- Given new text exceeding 2000 characters, when submitted as an edit, then it is rejected with 400 and a clear error message.
- Given the review being edited is currently hidden, when its author edits it, then the edit is saved but the review's status remains hidden.
- Given an edit targets a review id that does not exist, when submitted, then 404 is returned.

### FR-015: Member deletes their own review

Traces to: UR-006, NFR-003

Only a review's author, or a staff account (per the moderation power in UR-008/NFR-003), may delete a review (NFR-003). Deletion is permanent removal: the review no longer appears anywhere and no longer counts toward its flavor's average rating or review count.

Acceptance criteria:

- Given a member viewing their own review, when they delete it, then the review is permanently removed and no longer appears on the flavor or counts toward its average rating or review count.
- Given an attempt to delete a review by anyone other than its author or a staff account, when submitted, then the request is refused with 403.
- Given a delete targets a review id that does not exist, when submitted, then 404 is returned.

### FR-016: Guide a member to edit instead of re-submitting a review

Traces to: UR-005, UR-006

When a member who already reviewed a flavor is rejected for trying to create a second one, the screen shows their existing review's edit form instead of leaving them on a dead-end error.

Acceptance criteria:

- Given a member who already has a review on a flavor, when they open that flavor's page, then the Edit your review form is shown in place of the Write a review form so they are never shown a create form they cannot use.
- Given such a member's create attempt is rejected by the server as a fallback, when the rejection is received, then the page switches to showing the Edit your review form pre-filled with their existing review.

## FEAT-05: Review Moderation

Staff keep reviews appropriate by hiding or removing ones that break the guidelines — the vertical slice covering UR-008, with hiding decided as one-way with no un-hide.

### FR-017: Staff hides a review

Traces to: UR-008, NFR-003

A signed-in staff account may hide a review that breaks the guidelines. As decided, hiding is one-way: once hidden, no action in the system reverses it — the only further action available on it is removal (FR: Staff removes a review), not un-hiding. A hidden review's data is kept, not purged, but it is excluded from the flavor's public review list and from its average-rating and review-count calculations. Non-staff accounts and unauthenticated visitors are refused.

Acceptance criteria:

- Given a signed-in staff account, when they hide a visible review, then the review's status becomes hidden and it no longer appears in the flavor's public review list.
- Given a hidden review, when its flavor's average rating and review count are computed, then that review is excluded from the calculation.
- Given a review is already hidden, when staff hide it again, then the request succeeds with no change (idempotent), since no un-hide action exists to undo first.
- Given a visitor who is not signed in, when they attempt to hide a review, then the request is refused with 401.
- Given a signed-in account without staff privileges, when they attempt to hide a review, then the request is refused with 403.
- Given a review id that does not exist, when a hide is submitted, then 404 is returned.

### FR-018: Staff removes a review

Traces to: UR-008, NFR-003

A signed-in staff account may permanently delete any review that breaks the guidelines — visible or already hidden, their own or another member's — using the same permanent-removal behaviour as the author's own delete (NFR-003: only the author or staff may remove a review). Non-staff accounts attempting to remove a review that is not their own are refused.

Acceptance criteria:

- Given a signed-in staff account, when they remove any review (visible or hidden, their own or another member's), then it is permanently deleted and no longer counted in the flavor's review list or rating calculations.
- Given a signed-in account without staff privileges, when they attempt to remove a review that is not their own, then the request is refused with 403.
- Given a review id that does not exist, when a staff removal is submitted, then 404 is returned.
- Given a visitor who is not signed in, when they attempt to remove a review, then the request is refused with 401.

### FR-019: Confirm before staff hides or removes a review

Traces to: UR-008

Hiding is one-way and removal is permanent, so staff must see and confirm the consequence before either action takes effect.

Acceptance criteria:

- Given staff selects Hide on a review, when the confirmation prompt explains it cannot later be un-hidden, then it is hidden only if staff confirms.
- Given staff selects Delete on a review, when the confirmation prompt explains the review will be permanently deleted, then it is deleted only if staff confirms.
- Given staff cancels either prompt, when they do so, then the review's status is unchanged.

## Data model

### Account

A registered Scoops user, identified by email and password. May hold staff privilege, determined by the staff allowlist read at server startup rather than granted in-app.

| Field | Type | Required | Notes |
|---|---|---|---|
| id | string | yes | System-assigned unique identifier. |
| email | string | yes | Sign-in identifier; unique case-insensitively. |
| passwordHash | string | yes | scrypt hash and salt of the account password; never stored or logged in plain text. |
| isStaff | boolean | yes | True if the account's email was found on the staff allowlist file as of its last sign-up or sign-in; re-evaluated on each sign-in. |
| createdAt | datetime | yes | When the account was created. |

### Session

A server-side record backing the HttpOnly session cookie issued at sign-in.

| Field | Type | Required | Notes |
|---|---|---|---|
| id | string | yes | System-assigned unique identifier; value held in the HttpOnly session cookie. |
| accountId | reference → Account | yes | The Account this session belongs to. |
| createdAt | datetime | yes | When the session was created. |
| expiresAt | datetime | yes | 24 hours after createdAt; the session is invalid after this time. |

### Flavor

An ice-cream flavor in the catalog, maintained by staff.

| Field | Type | Required | Notes |
|---|---|---|---|
| id | string | yes | System-assigned unique identifier. |
| name | string | yes | Flavor name. |
| description | text | yes | Flavor description shown on its catalog and detail entries. |
| tags | text | no | Free-form tag strings staff type per flavor (e.g. dairy-free, vegan, seasonal), stored as a list; no managed vocabulary. |
| createdAt | datetime | yes | When the flavor was added. |
| updatedAt | datetime | yes | When the flavor was last edited. |

### Review

One member's star rating and optional text for one flavor.

| Field | Type | Required | Notes |
|---|---|---|---|
| id | string | yes | System-assigned unique identifier. |
| flavorId | reference → Flavor | yes | The Flavor this review is about. |
| accountId | reference → Account | yes | The Account that wrote this review (its author). |
| rating | integer | yes | Star rating from 1 to 5; values outside this range are rejected. |
| text | text | no | Optional written review text; rejected if over 2000 characters. |
| status | enum | yes | visible by default; set to hidden one-way by staff moderation (DEC-001) — the data is kept, not purged, but hidden reviews are excluded from public display and from rating/popularity calculations. |
| createdAt | datetime | yes | When the review was submitted. |
| updatedAt | datetime | yes | When the review was last edited or its status last changed. |

## API operations

| Operation | Kind | Who | What it does | Errors |
|---|---|---|---|---|
| SignUp | command | Visitor | Creates an Account with email and password, determines staff status from the allowlist, and starts a session. | email already registered → 400 {error}; email is malformed → 400 {error}; password shorter than the minimum length → 400 {error} |
| SignIn | command | Account holder | Authenticates email and password, re-evaluates staff status against the allowlist, and creates a new server-side session held in an HttpOnly cookie that expires after 24 hours. | email not registered or password incorrect → 401 {error} (generic message that does not reveal which was wrong) |
| SignOut | command | Signed-in account holder | Invalidates the current session and clears the session cookie. | - |
| ListFlavors | query | Visitor | Returns the flavor catalog, optionally filtered by name, tag and minimum average rating, and sorted by rating or popularity (number of visible reviews). | - |
| GetFlavor | query | Visitor | Returns one flavor's details, its average rating over visible reviews, and its list of visible reviews (each with rating, text and the reviewer's email). | flavor id does not exist → 404 {error} |
| CreateFlavor | command | Staff | Adds a new flavor with name, description and zero or more free-form tags. | requester not signed in → 401 {error}; requester signed in but not staff → 403 {error}; name missing → 400 {error} |
| UpdateFlavor | command | Staff | Edits an existing flavor's name, description and/or tags. | requester not signed in → 401 {error}; requester signed in but not staff → 403 {error}; flavor id does not exist → 404 {error} |
| DeleteFlavor | command | Staff | Removes a flavor and cascades deletion to all of its reviews. | requester not signed in → 401 {error}; requester signed in but not staff → 403 {error}; flavor id does not exist → 404 {error} |
| CreateReview | command | Signed-in member (including staff) | Creates the member's review for a flavor: a 1-5 star rating and optional text up to 2000 characters. Rejected if the member already has a review on that flavor. | requester not signed in → 401 {error}; flavor id does not exist → 404 {error}; rating outside 1-5 → 400 {error}; text exceeds 2000 characters → 400 {error}; member already has a review on this flavor → 400 {error} directing them to edit their existing review |
| UpdateReview | command | Review author | Edits the rating and/or text of the author's own review, including a currently hidden one (which remains hidden afterward). | rating outside 1-5 → 400 {error}; text exceeds 2000 characters → 400 {error}; review id does not exist → 404 {error} |
| DeleteReview | command | Review author or Staff | Permanently deletes a review. Allowed for the review's own author, or for any staff account moderating a review (own or another's), visible or hidden. | requester is neither the review's author nor staff → 403 {error}; review id does not exist → 404 {error} |
| HideReview | command | Staff | Sets a review's status to hidden, one-way (no un-hide action exists). Hidden reviews are excluded from public display and from rating/popularity calculations, but their data is kept, not purged. | requester not signed in → 401 {error}; requester signed in but not staff → 403 {error}; review id does not exist → 404 {error} |

## Screens

The pages of the app as a user moves through it. The built app shows each at `#/<id>`.

### Flavor Catalog (`catalog`)

Let any visitor browse, search, filter and sort the flavor catalog, and let signed-in staff add, edit and remove flavors in the same place.
For: Visitor, Member, Staff
Delivers: FR-005, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012

Layout, top to bottom:

- Summary: Account — Signed in as {email} with a Staff badge if applicable [Sign out], or Not signed in [Sign in] [Sign up]
- Filter: Search & sort flavors — Name contains (optional, text), Tag (optional, text), Minimum rating (optional, select 1–5 stars), Sort by (select: Rating, Popularity) [Apply] [Clear]
- Form: Add a new flavor (staff only) — Name (required, up to 200 characters), Description (required, up to 2000 characters), Tags (optional, comma-separated) [Add flavor]
- Table: Flavors — Name, Tags, Average rating (or 'No ratings yet'), Review count [View] [Edit] [Delete]
- Form: Edit flavor (staff, shown in place of the row when Edit is selected) — Name (required, up to 200 characters), Description (required, up to 2000 characters), Tags (optional, comma-separated) [Save changes] [Cancel]

Navigation:

- Select a flavor's name or [View] → Flavor Detail
- [Sign in] or [Sign up] → Account
- After [Sign out] → remains on Catalog, shown as a visitor

States and feedback:

- Loading: Loading flavors…
- Empty: No flavors match your filters — try Clear to see the full catalog
- Empty: No flavors yet — staff can add the first one above
- Error: a banner message if the catalog fails to load, e.g. 'Could not load flavors — try again'
- Error: the server's message shown under the Name or Description field when adding or editing a flavor fails validation
- Confirm: a prompt appears before Delete, warning that the flavor's reviews will also be permanently deleted
- Error: a banner message if deleting a flavor fails, e.g. 'Could not delete flavor — try again'
- Success: 'Flavor added' / 'Flavor updated' / 'Flavor removed' confirmation after each action; the list refreshes while keeping the active filters and sort

Actions: Apply → ListFlavors; Clear → ListFlavors; Add flavor → CreateFlavor; View; Edit; Save changes → UpdateFlavor; Cancel; Delete → DeleteFlavor; Sign in; Sign up; Sign out → SignOut

### Flavor Detail (`flavor-detail`)

Show one flavor's description, average rating and reviews; let a signed-in member write, edit or delete their own review; let staff hide or remove reviews that break the guidelines.
For: Visitor, Member, Staff
Delivers: FR-006, FR-013, FR-014, FR-015, FR-017, FR-018, FR-019, FR-016

Layout, top to bottom:

- Summary: Account — Signed in as {email} with a Staff badge if applicable [Sign out], or Not signed in [Sign in] [Sign up]
- Detail: Flavor — Name, Description, Tags, Average rating (e.g. '4.3 ★ from 12 reviews' or 'No ratings yet') [Back to catalog]
- Form: Write a review (signed-in members, shown only if you have not yet reviewed this flavor) — Rating (required, 1–5 stars), Review text (optional, up to 2000 characters) [Submit review]
- Form: Edit your review (shown in place of the write form if you already reviewed this flavor) — Rating (required, 1–5 stars), Review text (optional, up to 2000 characters) [Save changes] [Delete review]
- List: Reviews — Reviewer email, Star rating, Review text, Posted date [Edit] [Delete] [Hide]

Navigation:

- [Back to catalog] → Catalog
- [Sign in] or [Sign up] → Account

States and feedback:

- Loading: Loading flavor details…
- Empty: No reviews yet — be the first to share one
- Error: 'This flavor could not be found — it may have been removed' if the flavor id no longer exists
- Error: the server's message shown under the Rating or Review text field when submitting or editing a review fails validation
- Error: 'You have already reviewed this flavor — edit your review below instead' shown if a second review is attempted
- Confirm: a prompt appears before Delete review (own or staff) and before Hide, describing the consequence (permanent removal, or permanent exclusion from public view)
- Success: 'Review submitted' / 'Review updated' / 'Review deleted' / 'Review hidden' confirmation after each action; the review list and average rating refresh

Actions: Back to catalog; Submit review → CreateReview; Save changes → UpdateReview; Delete review → DeleteReview; Edit; Delete → DeleteReview; Hide → HideReview; Sign in; Sign up; Sign out → SignOut

### Account (`account`)

Let a visitor create an account or sign in, and let a signed-in account holder sign out.
For: Visitor, Member, Staff
Delivers: FR-001, FR-002, FR-003, FR-004

Layout, top to bottom:

- Form: Sign up — Email (required, valid email format), Password (required, minimum 8 characters) [Create account]
- Form: Sign in — Email (required), Password (required) [Sign in]
- Summary: Session — Signed in as {email} with a Staff badge if applicable [Sign out]

Navigation:

- After [Create account] or [Sign in] → Catalog
- After [Sign out] → Catalog, shown as a visitor

States and feedback:

- Error: the server's message shown under the Email or Password field on sign-up (e.g. 'Email already registered', 'Password must be at least 8 characters')
- Error: a single generic message under the sign-in form on failure, e.g. 'Incorrect email or password' (does not reveal which was wrong)

Actions: Create account → SignUp; Sign in → SignIn; Sign out → SignOut

## Visual design

A warm, appetite-inducing, friendly design for ice-cream lovers casually browsing and chatting about flavors, kept just as simple for the shop staff who tidy up the menu in the same space.

Colours: accent #c13566, background #fff8f0, surface #ffffff, text #3b2a24. Type: rounded · Corners: round · Density: comfortable · Navigation: top

## Assumptions

- Successful sign-up automatically starts a signed-in session (sign-up and the first sign-in are combined), since the URS requires sign-in to attribute reviews but does not say whether signup and signin are separate steps.
- Sign-up email uniqueness is enforced case-insensitively.
- Filtering flavors by name (UR-003) uses a case-insensitive substring match; filtering by tag (UR-003) matches an exact free-form tag string case-insensitively; the minimum-rating filter is inclusive (average rating ≥ threshold).
- Sorting by rating or popularity (UR-003, DEC-006) defaults to descending (highest first); a flavor with no reviews ranks lowest (0 reviews / no rating) rather than causing an error.
- Because DEC-001 makes staff hiding one-way with no un-hide action, the system has no un-hide operation at all; staff's only further action on an already-hidden review is to remove it outright.
- A password minimum length is required for sign-up since NFR-002 only specifies review validation, not password rules; defaulted to 8 characters pending confirmation (see questions).
- A member's own edit of a review that staff has hidden is assumed to be allowed but does not restore the review to visible — hidden stays hidden regardless of author edits — pending confirmation (see questions).
- A flavor's average rating, review count, and popularity ranking are computed only from visible reviews, excluding hidden ones, pending confirmation (see questions).
- FR: Member edits their own review: no requirement, answer or decision asks for "Given an attempt to edit a review by anyone other than its author (including another member or a staff account), when submitted, then the request is refused with 403."; it now reads "Given an attempt to edit a review by anyone other than its author or a staff account, when submitted, then the request is refused with 403." (NFR-003 ('Only a review's author or a staff member may change or remove it') asks for edits by a staff member to be permitted, not refused; only non-author, non-staff edit attempts should be refused.)
- Interface: Browsing and staff flavor management share one Catalog screen (filters, the add form and each row's Edit/Delete) rather than a separate staff-only page, since the same list, its create form and its row actions belong together.
- Interface: Sign-up and sign-in live together on one Account screen rather than separate pages, since the app has few screens and no role chooses between them beforehand.
- Interface: The flavor list and the review list show the full set with no pagination, given the small scale implied by a single-shop JSON-file store.
- Interface: The sign-up password field enforces the minimum length the functional spec assumed (8 characters); this is inherited from FR-001, not newly introduced here.
- Interface: The 1–5 star rating is entered with a clickable star widget on the review form, and the minimum-rating filter is a dropdown of whole-star thresholds (1–5), rather than free-text numeric entry.
- Interface: Destructive-action confirmations use a simple OK/Cancel prompt, not a typed-confirmation safeguard.
- Interface: Flavor tags are entered and displayed as a comma-separated text field rendered as small chips, consistent with the free-form tag decision.

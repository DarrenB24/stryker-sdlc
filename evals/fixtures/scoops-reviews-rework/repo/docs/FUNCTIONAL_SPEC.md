# Functional spec: Scoops

Version 2, accepted.

Scoops will be built as a Node.js (built-in modules only) web app with a JSON-file store, a vanilla-JS single-page frontend, and session-based email/password authentication, delivering six vertical-slice features: flavor catalog browsing, search/filter/sort, member accounts, member reviews, staff flavor management, and staff review moderation. Every grill-down decision (soft-deleted flavors, two-state hide/remove moderation, review-count popularity, unrated-flavor handling, fixed tag list, unique display names, and an 8-character password minimum) is enforced end-to-end in the data model, API and screens.

## FEAT-01: Flavor Catalog Browsing

Visitors, members and staff browse the full list of active flavors and open a flavor to see its details, average rating and visible reviews.

### FR-001: Visitors browse the full flavor catalog

Traces to: UR-001, NFR-001

The catalog page lists every active (non-archived) flavor as a single full list, without pagination or infinite scroll (decision: catalog list size handling). Each entry shows the flavor's name, description and tags. The page returns within 2 seconds under normal use. No placeholder data is shown; the list reflects exactly what the API returns.

Acceptance criteria:

- Given at least one active flavor exists, When a visitor opens the catalog page, Then every active flavor's name, description and tags are shown in one unpaginated list.
- Given an archived flavor exists, When a visitor opens the catalog page, Then the archived flavor does not appear.
- Given normal load conditions, When the catalog page is requested, Then it returns within 2 seconds.
- Given no flavors exist, When a visitor opens the catalog page, Then an empty list is shown with no error.

### FR-002: Visitors view a flavor's detail page with rating and reviews

Traces to: UR-002, UR-008

Opening a flavor shows its name, description, tags, average star rating and the list of its visible reviews, each showing the reviewer's display name, star rating, optional text and date. If a flavor has zero visible reviews, the average rating is shown as "No ratings yet" rather than 0 (decision: flavors with zero reviews). Hidden and removed reviews never appear in this list.

Acceptance criteria:

- Given a flavor has one or more visible reviews, When a visitor opens its detail page, Then the page shows the flavor's details, the average of visible review ratings, and each visible review's display name, rating and text.
- Given a flavor has zero visible reviews, When a visitor opens its detail page, Then the average rating is shown as "No ratings yet".
- Given a flavor has a hidden review and a removed review, When a visitor opens its detail page, Then neither review appears in the list.
- Given a flavor id does not exist or is archived, When a visitor requests its detail page, Then a not-found response is returned.

## FEAT-02: Flavor Discovery (Search, Filter, Sort)

Visitors narrow the catalog by name search and tag/rating filters, and sort results by rating or popularity.

### FR-003: Visitors search flavors by name

Traces to: UR-003

The catalog can be narrowed by a text search matched against flavor names. Search can be combined with tag and minimum-rating filters and with any sort option in the same request.

Acceptance criteria:

- Given flavors named "Vanilla Bean" and "Chocolate", When a visitor searches "van", Then only "Vanilla Bean" is returned.
- Given a search term matching no flavor name, When a visitor searches, Then an empty result list is returned with no error.
- Given a search term combined with a tag filter, When a visitor submits both, Then only flavors matching both conditions are returned.

### FR-004: Visitors filter flavors by tag and minimum rating

Traces to: UR-003

Visitors filter the catalog by one or more tags drawn from the fixed, staff-managed tag list, and/or by a minimum average rating from 1 to 5. Flavors with zero visible reviews are excluded from any minimum-rating filter result (decision: flavors with zero reviews).

Acceptance criteria:

- Given flavors tagged "vegan" and "dairy-free" exist, When a visitor filters by tag "vegan", Then only flavors tagged "vegan" are returned.
- Given a minimum rating of 4 is set, When a visitor applies the filter, Then only flavors whose average of visible reviews is 4 or higher are returned.
- Given a flavor has zero visible reviews, When a visitor filters by any minimum rating, Then that flavor is excluded from the results.
- Given a minimum rating outside 1-5 is submitted, When the filter is applied, Then the request is rejected with a 400 error.

### FR-005: Visitors sort flavor results by rating or popularity

Traces to: UR-003

Catalog results can be sorted by average rating (highest first) or by popularity, defined as the count of visible reviews, highest first (decision: definition of popularity sort). Flavors with zero visible reviews always sort last, regardless of sort option.

Acceptance criteria:

- Given flavors with different average ratings, When a visitor sorts by rating, Then results are ordered from highest to lowest average rating.
- Given flavors with different visible review counts, When a visitor sorts by popularity, Then results are ordered from most to fewest visible reviews.
- Given a flavor has zero visible reviews, When any sort is applied, Then that flavor appears after all rated flavors.

## FEAT-03: Member Accounts & Authentication

Visitors create an account and sign in with email and password to become members; sessions are server-side and time-limited.

### FR-006: Visitor creates a member account

Traces to: UR-004

A visitor signs up with an email, a password of at least 8 characters with no other complexity rule (decision: password policy), and a display name of 2-30 characters that is unique across all members (decision: display name uniqueness). The email must also be unique. The password is hashed and salted (scrypt) before storage and is never stored or logged in plain text. On success a server-side session is created, set as an HttpOnly cookie, and expires after 24 hours.

Acceptance criteria:

- Given a new email, a password of 8+ characters and a unique display name of 2-30 characters, When the visitor submits sign-up, Then a member account is created and a session cookie is set.
- Given an email already registered, When sign-up is submitted, Then it is rejected with a 400 error.
- Given a password shorter than 8 characters, When sign-up is submitted, Then it is rejected with a 400 error.
- Given a display name shorter than 2 or longer than 30 characters, or already used by another member, When sign-up is submitted, Then it is rejected with a 400 error.

### FR-007: Member signs in and signs out

Traces to: UR-004

A registered member signs in with email and password; on success a server-side session is created as an HttpOnly cookie expiring after 24 hours. Staff status is determined by checking the signed-in email against the staff allowlist file, not by a stored field. Signing out ends the session immediately.

Acceptance criteria:

- Given a correct email and password, When the member signs in, Then a session cookie is set and the member is recognized as signed in.
- Given an incorrect email or password, When sign-in is attempted, Then it is refused with an authentication error.
- Given an email on the staff allowlist signs in successfully, When they access a staff-only action, Then they are treated as staff.
- Given a signed-in member chooses sign out, When the action is submitted, Then their session is invalidated immediately.
- Given a session older than 24 hours, When a request is made, Then the member is treated as signed out.

## FEAT-04: Member Reviews

Signed-in members write, edit and delete their own one review per flavor.

### FR-008: Member submits a rating and review on a flavor

Traces to: UR-005, NFR-002

A signed-in member submits one review per flavor they have not already reviewed; an existing visible or hidden review on that flavor blocks a new submission, while a removed review frees the slot (decision: resubmission after moderation). A review has a required star rating from 1 to 5 and optional text up to 2000 characters; a rating outside 1-5 or text over 2000 characters is rejected with a clear error. On success the review is created with status "visible" and the flavor's average rating and review count are recalculated from visible reviews only.

Acceptance criteria:

- Given a signed-in member has not reviewed a flavor, When they submit a rating of 1-5 and optional text up to 2000 characters, Then the review is created as visible and the flavor's average rating and review count update to include it.
- Given a member already has a visible review on a flavor, When they attempt to submit another review on it, Then the request is rejected with a 400 error.
- Given a member has a hidden review on a flavor, When they attempt to submit a new review on it, Then the request is rejected with a 400 error.
- Given a member's prior review on a flavor was removed by staff, When they submit a new review on that flavor, Then it is accepted.
- Given a rating outside 1-5, When submission is attempted, Then it is rejected with a 400 error.
- Given review text over 2000 characters, When submission is attempted, Then it is rejected with a 400 error.
- Given a visitor who is not signed in, When they attempt to submit a review, Then the request is refused with an authentication error.

### FR-009: Member edits their own review

Traces to: UR-006, NFR-003, NFR-002

Only the author of a review may edit it; edit controls do not appear on another member's review. Editing updates the rating (1-5) and/or text (up to 2000 characters) and recalculates the flavor's average rating. Pending confirmation (question process.member_edit_delete_moderated_review), this spec assumes a review hidden or removed by staff cannot be edited by its author until staff unhide it or, for removed reviews, the member submits a fresh review.

Acceptance criteria:

- Given a member owns a visible review, When they submit an edited rating and/or text within limits, Then the review is updated and the flavor's average rating is recalculated.
- Given a member attempts to edit another member's review, When the request is made, Then it is refused with a 403 error.
- Given a member attempts to edit their own hidden or removed review, When the request is made, Then it is refused with a 403 error.
- Given an edited rating outside 1-5 or text over 2000 characters, When submitted, Then it is rejected with a 400 error.

### FR-010: Member deletes their own review

Traces to: UR-006, NFR-003

Only the author of a review may delete it. Deleting a visible review removes it and recalculates the flavor's average rating and review count; deleting it frees the member to submit a new review on that flavor.

Acceptance criteria:

- Given a member owns a visible review, When they delete it, Then it is removed, the flavor's average rating and review count update, and the member may later submit a new review on that flavor.
- Given a member attempts to delete another member's review, When the request is made, Then it is refused with a 403 error.
- Given a member attempts to delete their own hidden review, When the request is made, Then it is refused with a 403 error pending staff action on that review.

## FEAT-05: Staff Flavor Catalog Management

Staff maintain the flavor catalog: adding, editing and archiving flavors, and managing the fixed tag list used to classify them.

### FR-011: Staff adds a new flavor

Traces to: UR-007

A staff member (an email on the staff allowlist) adds a flavor with a name, description and zero or more tags selected from the fixed tag list. The new flavor appears in the catalog as active with no reviews.

Acceptance criteria:

- Given a staff member supplies a name, description and valid tags, When they submit, Then the flavor is created as active and appears in the catalog.
- Given a non-staff user attempts to add a flavor, When the request is made, Then it is refused with a 403 error.
- Given a missing name or description, When submission is attempted, Then it is rejected with a 400 error.
- Given a tag not on the fixed list, When submission is attempted, Then it is rejected with a 400 error.

### FR-012: Staff edits an existing flavor

Traces to: UR-007

Staff update a flavor's name, description and/or tags; changes appear immediately in the catalog and on the detail page.

Acceptance criteria:

- Given a staff member edits a flavor's name, description or tags, When they submit, Then the catalog and detail page reflect the change.
- Given a non-staff user attempts to edit a flavor, When the request is made, Then it is refused with a 403 error.
- Given an edit targets a flavor id that does not exist, When submitted, Then it is rejected with a 404 error.

### FR-013: Staff archives a flavor

Traces to: UR-007

Staff remove a flavor from the catalog by archiving it (soft delete, decision: flavor removal and existing reviews): its status becomes "archived" and it and its reviews are retained in storage for integrity, but it no longer appears in catalog browsing, search/filter/sort results, or detail pages to visitors and members.

Acceptance criteria:

- Given a staff member archives a flavor, When the action completes, Then the flavor no longer appears in the catalog, search results or sort results.
- Given a flavor with existing reviews is archived, When the action completes, Then the flavor record and its reviews remain stored and are not deleted.
- Given a non-staff user attempts to archive a flavor, When the request is made, Then it is refused with a 403 error.
- Given an already-archived flavor is archived again, When the request is made, Then it is rejected with a 400 error.

### FR-014: Staff maintain the fixed tag vocabulary

Traces to: UR-001, UR-003, UR-007

Staff add new tags to the fixed, shared tag list used for flavor tagging and catalog filtering (decision: tag vocabulary is a fixed list, not free text per flavor).

Acceptance criteria:

- Given a staff member adds a new tag name, When they submit, Then the tag becomes available for assigning to flavors and for catalog filtering.
- Given a tag name that already exists, When submission is attempted, Then it is rejected with a 400 error.
- Given a non-staff user attempts to add a tag, When the request is made, Then it is refused with a 403 error.

## FEAT-06: Staff Review Moderation

Staff hide, unhide and permanently remove member reviews that break guidelines.

### FR-015: Staff hides a review

Traces to: UR-008

Staff hide a review that breaks guidelines; hiding is reversible (decision: hide vs remove semantics). Staff may optionally record a free-text reason (decision: reason capture for moderation). A hidden review no longer appears to visitors or members and is excluded from the flavor's average rating and review count (decision: hidden/removed review counting), but remains visible to staff for moderation.

Acceptance criteria:

- Given a visible review, When staff hide it with or without a reason, Then its status becomes hidden, it disappears from the public review list, and the flavor's average rating and review count are recalculated excluding it.
- Given a non-staff user attempts to hide a review, When the request is made, Then it is refused with a 403 error.
- Given a review is already hidden or removed, When staff attempt to hide it again, Then the request is rejected with a 400 error.

### FR-016: Staff unhides a previously hidden review

Traces to: UR-008

Staff reverse a hide action, restoring a hidden review to visible status. The review reappears to visitors and is included again in the flavor's average rating and review count.

Acceptance criteria:

- Given a hidden review, When staff unhide it, Then its status becomes visible, it reappears on the flavor detail page, and the flavor's average rating and review count are recalculated to include it.
- Given a non-staff user attempts to unhide a review, When the request is made, Then it is refused with a 403 error.
- Given a review that is not currently hidden, When staff attempt to unhide it, Then the request is rejected with a 400 error.

### FR-017: Staff permanently removes a review

Traces to: UR-008, UR-005

Staff permanently remove a review that breaks guidelines; removal is not reversible. Staff may optionally record a free-text reason. A removed review no longer appears to anyone, is excluded from the flavor's average rating and review count, and frees the author to submit a new review on that flavor (decision: resubmission after moderation).

Acceptance criteria:

- Given a visible or hidden review, When staff remove it with or without a reason, Then its status becomes removed and it disappears from the review list for everyone, and the flavor's average rating and review count are recalculated excluding it.
- Given a review is removed, When its author later submits a new review on the same flavor, Then the new submission is accepted.
- Given a non-staff user attempts to remove a review, When the request is made, Then it is refused with a 403 error.
- Given a review already removed, When staff attempt to remove it again, Then the request is rejected with a 400 error.

## Data model

### Flavor

An ice cream flavor in the catalog.

| Field | Type | Required | Notes |
|---|---|---|---|
| name | string | yes | Flavor name shown on catalog and detail pages. |
| description | text | yes | Free-text description of the flavor. |
| status | enum | yes | Active flavors appear in the catalog; archived flavors are soft-deleted and hidden from all visitor/member views but retained for data integrity. |
| average_rating | decimal | no | Computed mean of visible reviews' ratings, rounded to one decimal place; null/absent when there are zero visible reviews (shown as "No ratings yet"). |
| review_count | integer | no | Count of visible reviews on this flavor; used for the popularity sort. |
| created_at | datetime | yes | - |
| updated_at | datetime | yes | - |

### Tag

An entry in the fixed, staff-managed tag vocabulary (e.g. dairy-free, vegan, seasonal).

| Field | Type | Required | Notes |
|---|---|---|---|
| name | string | yes | The tag's display text, used for both flavor labeling and catalog filtering. |

### Member

A signed-in user who writes, edits and deletes their own reviews. Staff status is not stored here; it is derived from the staff allowlist file by matching email.

| Field | Type | Required | Notes |
|---|---|---|---|
| email | string | yes | Login identifier; also checked against the staff allowlist to grant staff actions. |
| password_hash | string | yes | Scrypt hash and salt of the member's password; plain text is never stored or logged. |
| display_name | string | yes | Public name shown on the member's reviews; 2-30 characters, unique across all members. |
| created_at | datetime | yes | - |

### Review

A member's 1-5 star rating plus optional written comment on one flavor.

| Field | Type | Required | Notes |
|---|---|---|---|
| rating | integer | yes | Star rating from 1 to 5. |
| text | text | no | Optional review text, up to 2000 characters. |
| status | enum | yes | visible = shown and counted; hidden = reversibly moderated out, excluded from averages, author's slot still occupied; removed = permanently moderated out, excluded from averages, frees the author's slot. |
| moderation_reason | text | no | Optional free-text reason staff record when hiding or removing a review. |
| moderated_at | datetime | no | When the review was last hidden, unhidden or removed. |
| created_at | datetime | yes | - |
| updated_at | datetime | yes | - |

## API operations

| Operation | Kind | Who | What it does | Errors |
|---|---|---|---|---|
| listFlavors | query | visitor | Returns active flavors matching optional search, tag, and minimum-rating filters, in the requested sort order. | minRating is outside 1-5 → 400 {error} |
| getFlavor | query | visitor | Returns one active flavor's details plus its visible reviews. | flavor does not exist or is archived → 404 {error} |
| listTags | query | visitor | Returns the fixed tag vocabulary for filter controls and flavor forms. | - |
| signUp | command | visitor | Creates a member account and starts a session. | email already registered → 400 {error}; password shorter than 8 characters → 400 {error}; display name not 2-30 characters or already taken → 400 {error} |
| signIn | command | visitor | Authenticates a member and starts a session. | email/password do not match a member → 401 {error} |
| signOut | command | member | Ends the current session. | - |
| createFlavor | command | staff | Adds a new active flavor to the catalog. | requester is not staff → 403 {error}; name or description missing → 400 {error}; a tag is not on the fixed list → 400 {error} |
| updateFlavor | command | staff | Edits an existing flavor's name, description or tags. | requester is not staff → 403 {error}; flavor not found → 404 {error}; a tag is not on the fixed list → 400 {error} |
| archiveFlavor | command | staff | Soft-deletes a flavor, removing it from all visitor/member-facing views while retaining its data and reviews. | requester is not staff → 403 {error}; flavor not found → 404 {error}; flavor already archived → 400 {error} |
| createTag | command | staff | Adds a new tag to the fixed tag vocabulary. | requester is not staff → 403 {error}; tag name already exists → 400 {error} |
| createReview | command | member | Adds a review on a flavor the member has not already reviewed (unless their prior review was removed). | requester is not signed in → 401 {error}; flavor not found or archived → 404 {error}; member already has a visible or hidden review on this flavor → 400 {error}; rating outside 1-5 → 400 {error}; text over 2000 characters → 400 {error} |
| updateReview | command | member | Edits the author's own visible review. | requester is not signed in → 401 {error}; review not found → 404 {error}; requester is not the review's author → 403 {error}; review is hidden or removed → 403 {error}; rating outside 1-5 or text over 2000 characters → 400 {error} |
| deleteReview | command | member | Deletes the author's own visible review, freeing the flavor for a new review by that member. | requester is not signed in → 401 {error}; review not found → 404 {error}; requester is not the review's author → 403 {error}; review is hidden → 403 {error} |
| hideReview | command | staff | Reversibly hides a review, excluding it from public view and from average-rating/count calculations. | requester is not staff → 403 {error}; review not found → 404 {error}; review already hidden or removed → 400 {error} |
| unhideReview | command | staff | Restores a hidden review to visible status. | requester is not staff → 403 {error}; review not found → 404 {error}; review is not currently hidden → 400 {error} |
| removeReview | command | staff | Permanently removes a review, excluding it from public view and averages, and freeing the author's review slot on that flavor. | requester is not staff → 403 {error}; review not found → 404 {error}; review already removed → 400 {error} |

## Screens

| Screen | Who | Purpose | Shows | Actions |
|---|---|---|---|---|
| Catalog Browse Page | visitor | Browse, search, filter and sort the flavor catalog; entry point for all users. | Flavor list: name, description, tags, average rating or "No ratings yet", review count, Search box, tag filter checkboxes, minimum-rating filter, sort control, Signed-in member's display name and Sign Out control, when applicable | Search, Filter by tag/rating, Sort, Open flavor, Sign Out |
| Flavor Detail Page | member | View a flavor's full details and reviews; write, edit or delete the member's own review. | Flavor name, description, tags, average rating, List of visible reviews with display name, star rating, text, date, Write-review form (members only, if no active review on this flavor), Edit/delete controls shown only on the signed-in member's own review | Submit review, Edit my review, Delete my review |
| Sign Up / Sign In Page | visitor | Create a member account or sign in to an existing one. | Sign-up form: email, password, display name, Sign-in form: email, password | Create account, Sign in |
| Staff Flavor Management Page | staff | Add, edit and archive flavors, and maintain the fixed tag list. | List of all flavors (active and archived) with status, Add/edit flavor form: name, description, tag checkboxes, Tag list with an add-tag control | Add flavor, Edit flavor, Archive flavor, Add tag |
| Staff Review Moderation Page | staff | Review and moderate member reviews across the catalog. | List of reviews with flavor, author display name, rating, text, status (visible/hidden/removed), and any recorded moderation reason | Hide review, Unhide review, Remove review |

## Assumptions

- A flavor's average rating is the arithmetic mean of its visible reviews' ratings, rounded to one decimal place for display; it is never computed from hidden or removed reviews (per DEC-011).
- Flavor names are unique within the catalog.
- An archived flavor (DEC-001) is fully hidden from all visitor- and member-facing views (catalog list, search/filter/sort results, detail page); only its stored record and reviews are retained for integrity.
- No email verification step is required at sign-up, consistent with this being a locally deployed, single-shop system.
- No forgot-password / password-reset flow is included in this release; only sign-up and sign-in are in scope.
- Other than the restriction on editing/deleting a moderated review (see question process.member_edit_delete_moderated_review), there is no time limit on when a member may edit or delete their own review.
- Staff can add new tags to the fixed tag list but cannot delete a tag once created in this release, to avoid breaking existing flavor-tag references.
- Signing out invalidates the server-side session immediately, in addition to its 24-hour expiry.
- Staff status is not a stored database field; it is determined at request time by checking the signed-in member's email against the staff allowlist file (per constraints).

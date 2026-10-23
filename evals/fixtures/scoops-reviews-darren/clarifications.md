# Clarifications

Answers the product owner gave in the grill-down. They refine the URS.

## CL-001 Flavor removal and existing reviews

**Q:** When staff remove a flavor that already has member reviews attached, what happens to those reviews and the flavor record?

**A:** Soft delete / archive

## CL-002 Review author identity shown publicly

**Q:** What identity is displayed next to a member's review on flavor pages — a chosen display name, a masked email, or the full email?

**A:** Display name

## CL-003 Tag vocabulary: fixed list vs free text

**Q:** Are flavor tags chosen from a fixed, staff-managed list (e.g. dairy-free, vegan, seasonal), or can staff type any free-text tag per flavor?

**A:** Fixed list

## CL-004 Definition of 'popularity' sort

**Q:** UR-003 lets visitors sort by popularity — should that rank by number of reviews, a combined score of review volume and rating, or page views?

**A:** Review count

## CL-005 Hide vs remove semantics

**Q:** UR-008 says staff can 'hide or remove' a review — are these two distinct actions (hide = reversible/can be unhidden, remove = permanent), or do both mean the same permanent action?

**A:** Two distinct actions

## CL-006 Resubmission after moderation

**Q:** If a member's review on a flavor is hidden or removed by staff, can that member submit a new review for the same flavor afterward?

**A:** Allowed after removal only

## CL-007 Flavors with zero reviews

**Q:** How should a flavor with no reviews yet be handled for average-rating display, the minimum-rating filter, and rating-based sort?

**A:** Show as unrated, excluded

## CL-008 Member account deletion

**Q:** Is a member-initiated 'delete my account' action in scope for this release, and if so, does it delete their reviews too?

**A:** Out of scope for this release

## CL-009 Reason capture for moderation actions

**Q:** When staff hide or remove a review, should the system require or offer a recorded reason or category (e.g. spam, abuse, off-topic)?

**A:** Optional reason

## CL-010 Catalog list size handling

**Q:** Should the flavor catalog always render as a single full list, or be paginated/infinite-scroll once the flavor count passes some threshold?

**A:** Full list, no pagination

## CL-011 data.hidden_review_rating_counting

**Q:** Should hidden or removed reviews be excluded from a flavor's average rating and review count (used for the popularity sort), or only hidden from the visible review list?

**A:** Excluded from both

## CL-012 security.password_policy

**Q:** What minimum password requirements should account sign-up enforce?

**A:** Minimum 8 characters, no other rules

## CL-013 data.display_name_uniqueness

**Q:** Must a member's display name be unique across all members, and what length limit applies?

**A:** Unique, 2-30 characters

## CL-014 process.member_edit_delete_moderated_review

**Q:** Can a member edit or delete their own review while it is hidden by staff (before staff unhide or remove it)?

**A:** Locked while hidden

## CL-015 process.tag_filter_logic

**Q:** When a visitor selects multiple tags in the catalog filter, should matching flavors have any of the selected tags (OR) or all of them (AND)?

**A:** Match any selected tag (OR)

## CL-016 data.flavor_search_matching

**Q:** How should the name search match flavor names — substring anywhere, prefix only, or exact?

**A:** Case-insensitive substring match

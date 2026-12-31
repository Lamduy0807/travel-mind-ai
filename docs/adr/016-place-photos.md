# 016: Place photos from Wikimedia Commons, or a drawing

Date: 2026-12-31. Status: accepted (T6.8).

## Decision

- Photos come from the Wikimedia Commons API: free, no key, each file with its author and licence.
  No paid photo service and no uploads for now.
- Code chooses the photo, never a model. The file name must name the place, its page must name the
  destination, "view from" pictures are left out, and only CC0, public domain, CC BY and CC BY-SA
  are accepted. Otherwise the page shows our own drawing for the kind of place, labelled as one.
- The API server searches on demand (`GET /api/v1/plans/{run_id}/photos`), so old plans get photos
  too. Only place names and the destination are sent. Replies are cached for 30 days; at most 20
  places and 40 seconds per request.
- The browser loads the thumbnail straight from `thumb.wikimedia.org` (or `upload.wikimedia.org`)
  at 500 px, one of the sizes Wikimedia allows for this. The content security policy permits images
  from those two hosts only.

## Consequences

- Most places have no suitable photo: a trial found one for 3 of 13.
- A matching file name is not proof of what a picture shows, so a wrong photo is still possible.
- Wikimedia sees the visitor's IP address when a photo loads.
- A photo can be renamed or deleted on Commons; the drawing then appears.
- Wikimedia's User-Agent policy asks for contact details. Ours has none, to keep personal data out
  of requests, so requests may be limited or blocked. Add a project contact before wider use.

## Sources

- https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia
- https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy
- https://www.mediawiki.org/wiki/API:Etiquette
- https://www.mediawiki.org/wiki/Common_thumbnail_sizes

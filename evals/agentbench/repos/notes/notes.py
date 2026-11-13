"""A small notes library: add notes, list them and search them. Notes live in a plain list the caller keeps."""

MAX_TITLE = 80


def add(store, title, body=''):
    """Add a note and return it. The title is required and at most MAX_TITLE characters."""
    title = (title or '').strip()
    if not title:
        raise ValueError('A note needs a title.')
    if len(title) > MAX_TITLE:
        raise ValueError(f'A title is at most {MAX_TITLE} characters.')
    note = {'id': len(store) + 1, 'title': title, 'body': body or ''}
    store.append(note)
    return note


def search(store, text):
    """Notes whose title or body contains text, ignoring case."""
    text = (text or '').lower()
    return [n for n in store if text in n['title'].lower() or text in n['body'].lower()]

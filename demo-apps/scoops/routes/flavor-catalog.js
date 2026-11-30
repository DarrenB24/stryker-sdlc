// Read-only flavor catalog: browsing, search, filter and sort (no writes, no auth).

function ratingsFor(store, flavorId) {
  const visible = store.collection('reviews').all({ status: 'visible' }).filter(r => r.flavorId === flavorId);
  const reviewCount = visible.length;
  // FR-005/FR-008: zero-review flavors have no average and rank lowest in either sort.
  const averageRating = reviewCount === 0 ? null : Math.round((visible.reduce((sum, r) => sum + r.rating, 0) / reviewCount) * 10) / 10;
  return { averageRating, reviewCount };
}

export default function register(router, store) {
  router.get('/api/flavors', req => {
    const { name, tag, minRating, sortBy } = req.query;

    let flavors = store.collection('flavors').all().map(flavor => {
      const { averageRating, reviewCount } = ratingsFor(store, flavor.id);
      return {
        id: flavor.id,
        name: flavor.name,
        description: flavor.description,
        tags: flavor.tags || [],
        averageRating,
        reviewCount,
      };
    });

    // FR-007: filters combine with AND; each is ignored when not supplied.
    if (name && name.trim() !== '') {
      const needle = name.trim().toLowerCase();
      flavors = flavors.filter(f => f.name.toLowerCase().includes(needle));
    }
    if (tag && tag.trim() !== '') {
      const needle = tag.trim().toLowerCase();
      flavors = flavors.filter(f => f.tags.some(t => t.toLowerCase() === needle));
    }
    if (minRating !== undefined && minRating !== '') {
      const threshold = Number(minRating);
      if (Number.isFinite(threshold)) {
        flavors = flavors.filter(f => f.averageRating !== null && f.averageRating >= threshold);
      }
    }

    // FR-008: rating/popularity sort descending, with zero-review flavors ranked lowest; stable otherwise.
    if (sortBy === 'rating') {
      flavors = flavors
        .map((flavor, index) => ({ flavor, index }))
        .sort((a, b) => (b.flavor.averageRating ?? -1) - (a.flavor.averageRating ?? -1) || a.index - b.index)
        .map(({ flavor }) => flavor);
    } else if (sortBy === 'popularity') {
      flavors = flavors
        .map((flavor, index) => ({ flavor, index }))
        .sort((a, b) => b.flavor.reviewCount - a.flavor.reviewCount || a.index - b.index)
        .map(({ flavor }) => flavor);
    }

    return { flavors };
  });
}

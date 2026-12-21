// Median split spatial hierarchy for the portable CPU backend.
struct Bounds {
  float lo[3] = {1e20f, 1e20f, 1e20f}, hi[3] = {-1e20f, -1e20f, -1e20f};
  int left = -1, right = -1, start = 0, end = 0, axis = 0;
  void add(V p) {
    float a[] = {p.x, p.y, p.z};
    for (int i = 0; i < 3; i++) {
      lo[i] = min(lo[i], a[i]);
      hi[i] = max(hi[i], a[i]);
    }
  }
};
vector<Bounds> tree;
int split(int a, int b) {
  int idx = tree.size();
  tree.emplace_back();
  Bounds bounds;
  for (int i = a; i < b; i++) {
    bounds.add(tr[i].a);
    bounds.add(tr[i].b);
    bounds.add(tr[i].c);
  }
  int d = 0;
  for (int i = 1; i < 3; i++)
    if (bounds.hi[i] - bounds.lo[i] > bounds.hi[d] - bounds.lo[d])
      d = i;
  if (b - a <= 6) {
    bounds.start = a;
    bounds.end = b;
  } else {
    int mid = (a + b) / 2;
    auto key = [d](const Tri &t) {
      auto p = t.a + t.b + t.c;
      return d == 0 ? p.x : d == 1 ? p.y : p.z;
    };
    nth_element(tr.begin() + a, tr.begin() + mid, tr.begin() + b,
                [&](const Tri &x, const Tri &y) { return key(x) < key(y); });
    bounds.axis = d;
    bounds.left = split(a, mid);
    bounds.right = split(mid, b);
  }
  tree[idx] = bounds;
  return idx;
}
void traverse(Ray &r, bool shadow) {
  float o[] = {r.o.x, r.o.y, r.o.z}, dir[] = {r.d.x, r.d.y, r.d.z}, inv[3];
  for (int i = 0; i < 3; i++)
    inv[i] = dir[i] == 0 ? 1e30f : 1 / dir[i];
  int stack[64] = {0}, count = 1;
  while (count) {
    const Bounds &b = tree[stack[--count]];
    float nearDist = r.near, farDist = r.far;
    for (int i = 0; i < 3; i++) {
      float l = (b.lo[i] - o[i]) * inv[i], h = (b.hi[i] - o[i]) * inv[i];
      nearDist = max(nearDist, min(l, h));
      farDist = min(farDist, max(l, h));
    }
    if (nearDist > farDist)
      continue;
    if (b.left >= 0) {
      bool pos = inv[b.axis] > 0;
      stack[count++] = pos ? b.right : b.left;
      stack[count++] = pos ? b.left : b.right;
      continue;
    }
    for (int i = b.start; i < b.end; i++) {
      const Tri &t = tr[i];
      V e = t.b - t.a, f = t.c - t.a, p = cross(r.d, f), v = r.o - t.a;
      float det = dot(e, p);
      if (fabsf(det) < 1e-12f)
        continue;
      float u = dot(v, p) / det;
      if (u < 0 || u > 1)
        continue;
      V q = cross(v, e);
      float w = dot(r.d, q) / det;
      if (w < 0 || u + w > 1)
        continue;
      float distance = dot(f, q) / det;
      if (distance < r.near || distance >= r.far)
        continue;
      if (shadow) {
        r.far = -1;
        return;
      }
      r.far = distance;
      r.n = cross(e, f);
      r.u = u;
      r.v = w;
      r.prim = i;
      r.geom = 0;
    }
  }
}
#define rtcIntersect1(s, r, x) traverse(*(r), false)
#define rtcOccluded1(s, r, x) traverse(*(r), true)

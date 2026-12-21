#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>
using namespace std;
using P = void *;
using U = unsigned;
struct V {
  float x, y, z;
  V operator+(V a) const { return {x + a.x, y + a.y, z + a.z}; }
  V operator-(V a) const { return {x - a.x, y - a.y, z - a.z}; }
  V operator*(float s) const { return {x * s, y * s, z * s}; }
  V operator*(V s) const { return {x * s.x, y * s.y, z * s.z}; }
};
float dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
V norm(V v) { return v * (1 / sqrtf(max(1e-30f, dot(v, v)))); }
V cross(V a, V b) {
  return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
struct Tri {
  V a, b, c;
  float uv[6], mat;
};
struct alignas(16) Ray {
  V o;
  float near;
  V d;
  float time = 0, far = 1e9;
  U mask = ~0u, id = 0, flags = 0;
  V n;
  float u, v;
  U prim, geom = ~0u, more[16];
};
P scene;
vector<Tri> tr;
V mat[65536];
thread_local U seed;
#include "bvh.h"
float R() {
  seed ^= seed << 13;
  seed ^= seed >> 17;
  seed ^= seed << 5;
  return (seed >> 8) * 5.96046448e-8f;
}
V randv() {
  float z = 2 * R() - 1, w = sqrtf(1 - z * z), a = 6.2831853f * R();
  return {w * cosf(a), w * sinf(a), z};
}
float dayPower = 1, art = 1;
V sky = {3.1, 3.8, 4.7}, warm = {1, .925, .825}, sun = norm({.25, -1, .34});

struct Map {
  unsigned w = 0, h = 0;
  vector<unsigned char> rgb;
};
Map maps[65536];
V color(Ray &r, int m, V) {
  const auto &img = maps[m];
  if (!img.w)
    return mat[m] * mat[m];
  auto uv = tr[r.prim].uv;
  float u = uv[0] * (1 - r.u - r.v) + r.u * uv[2] + r.v * uv[4];
  float v = uv[1] * (1 - r.u - r.v) + r.u * uv[3] + r.v * uv[5];
  if (!isfinite(u) || !isfinite(v))
    return mat[m] * mat[m];
  unsigned x = min(img.w - 1, unsigned((u - floorf(u)) * img.w));
  unsigned y = min(img.h - 1, unsigned((v - floorf(v)) * img.h));
  auto p = &img.rgb[(y * img.w + x) * 3];
  V c = {p[0] / 255.f, p[1] / 255.f, p[2] / 255.f};
  return c * c;
}
V trace(V o, V d, int depth, V &al, V &normal) {
  Ray r{o, .00004f, d};
  rtcIntersect1(scene, &r, nullptr);
  if (r.geom == ~0u)
    return sky * (dayPower * (.85f + .36f * d.z));
  int m = tr[r.prim].mat;
  V n = norm(r.n);
  if (dot(n, d) > 0)
    n = n * (-1);
  V p = o + d * r.far;
  V c = color(r, m, p);
  if (!depth) {
    al = c;
    normal = n;
  }
  V l = norm(sun + randv() * .025f), lit = {};
  float co = dot(n, l);
  if (co > 0) {
    Ray sh{p, .00012f, l};
    rtcOccluded1(scene, &sh, nullptr);
    if (sh.far > 0)
      lit = V{1, .83, .63} * (co * 1.5f * dayPower);
  }
  V a, b;
  V v = norm(n + randv());
  if (depth < 3)
    lit = lit + trace(p, v, depth + 1, a, b);
  else {
    Ray q{p, .00012f, v};
    q.far = 1.25;
    rtcOccluded1(scene, &q, nullptr);
    lit = lit + warm * (q.far > 0 ? .55f * art : .15f * art);
  }
  if (depth == 0)
    return lit;
  return lit * c;
}

int main(int ac, char **av) {
  if (ac != 17)
    return 2;
  dayPower = atof(av[15]);
  art = atof(av[16]);
  FILE *f = fopen("work/tri2", "rb");
  if (!f || fseek(f, 0, 2))
    return 3;
  int N = ftell(f) / 64;
  if (N <= 0 || N > 12000000)
    return 3;
  rewind(f);
  tr.resize(N);
  if (fread(tr.data(), 64, N, f) != size_t(N))
    return 3;
  fclose(f);
  f = fopen("work/mats", "rb");
  if (!f || fread(mat, 12, 65536, f) != 65536)
    return 3;
  fclose(f);
  f = fopen("work/maps", "rb");
  if (!f)
    return 3;
  unsigned id;
  while (fread(&id, 4, 1, f)) {
    if (id >= 65536)
      return 3;
    auto &im = maps[id];
    if (!fread(&im.w, 4, 1, f) || !fread(&im.h, 4, 1, f) || !im.w || !im.h ||
        im.w > 8192 || im.h > 8192)
      return 3;
    im.rgb.resize(im.w * im.h * 3);
    if (fread(im.rgb.data(), 1, im.rgb.size(), f) != im.rgb.size())
      return 3;
  }
  fclose(f);
  split(0, N);
  int W = atoi(av[1]), H = atoi(av[2]), S = atoi(av[3]);
  if (W < 1 || W > 4096 || H < 1 || H > 4096 || S < 1 || S > 256)
    return 5;
  auto vec = [&](int i) -> V {
    return {float(atof(av[i])), float(atof(av[i + 1])), float(atof(av[i + 2]))};
  };
  V eye = vec(4), dir = norm(vec(7)), right = norm(vec(10)),
    up = norm(cross(right, dir));
  float lens = .5f / tanf(atof(av[13]) * .00872664626f);
  vector<V> raw(W * H), out(raw), alb(raw), nor(raw);
  atomic<int> row{0};
  vector<thread> threads;
  for (int j = 0; j < 10; j++)
    threads.emplace_back([&]() {
      for (int y; (y = row++) < H;) {
        seed = y + 1234;
        for (int x = 0; x < W; x++) {
          int i = y * W + x;
          V sum{}, aa{}, nn{};
          for (int k = 0; k < S; k++) {
            V a{1, 1, 1}, n{};
            int cols = int(sqrtf(float(S)));
            while (S % cols)
              --cols;
            float dx = (k % cols + R()) / cols,
                  dy = (k / cols + R()) / (S / cols);
            V d = norm(dir * lens + right * ((x + dx - W * .5f) / H) +
                       up * ((H * .5f - y - dy) / H));
            sum = sum + trace(eye, d, 0, a, n);
            aa = aa + a;
            nn = nn + n;
          }
          raw[i] = sum * (1.f / S);
          alb[i] = aa * (1.f / S);
          nor[i] = nn * (1.f / S);
        }
      }
    });
  for (auto &t : threads)
    t.join();
  // Filter indirect light separately. Never resample the printed albedo.
  for (int step : {1, 2, 4, 8}) {
    for (int y = 0; y < H; y++)
      for (int x = 0; x < W; x++) {
        const int i = y * W + x;
        V sum = raw[i];
        float weight = 1;
        for (int dy = -2; dy <= 2; dy++)
          for (int dx = -2; dx <= 2; dx++) {
            int a = x + dx * step, b = y + dy * step;
            if (a < 0 || a >= W || b < 0 || b >= H || (dx == 0 && dy == 0))
              continue;
            int j = b * W + a;
            V dn = nor[i] - nor[j], dc = alb[i] - alb[j];
            float normal = dot(dn, dn);
            if (normal > 0.7f)
              continue;
            float k = 1.f / ((1 + .5f * (dx * dx + dy * dy)) *
                             (1 + 10 * normal + 3 * dot(dc, dc)));
            sum = sum + raw[j] * k;
            weight += k;
          }
        out[i] = sum * (1 / weight);
      }
    raw.swap(out);
  }
  f = fopen(av[14], "wb");
  if (!f)
    return 4;
  fprintf(f, "P6\n%d %d\n255\n", W, H);
  for (int i = 0; i < W * H; i++) {
    V c = raw[i] * alb[i];
    for (float x : {c.x, c.y, c.z}) {
      x = max(0.f, x * .94f);
      x = x * (2.25 * x + .046) / (x * (2.43 * x + .59) + .14);
      fputc(clamp(int(255 * powf(x, .45455)), 0, 255), f);
    }
  }
  fclose(f);
  return 0;
}

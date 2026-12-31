// Three interlinked, closed surfaces. +Z is up, the front view looks along +Y.
// Dimensions are measured on the pendant centreline. The wire radius is separate.
void build(Model& m) {
    const double a = m.param("瓣宽", 8.8, 7.8, 10.2) / 2;
    const double b = m.param("瓣高", 13.0, 12.0, 16.0) / 2;
    const double flute = m.param("棱深", 0.035, 0, 0.055);
    const double wire = m.param("环丝半径", 0.44, 0.35, 0.50);

    m.torus("垂瓣", 96, 32, [&](double u, double v) {
         double t = tau * u, q = tau * v, x = cos(t), z = sin(t);
         // The normal follows the narrowing tip. A low relief twists along the drop.
         Vec3 centre{a * x * (1 - .23 * z), 0, b * z};
         Vec3 outward = unit({b * x, 0, a * (z + .23 * (x * x - z * z))});
         double r = (.86 - .28 * z + .06 * cos(6 * t)) * (1 + flute * cos(6 * q + 2 * t));
         return centre + (r * cos(q)) * outward + Vec3{0, -.82 * r * sin(q), 0};
     }).material("紫釉");

    auto& link = m.torus("扣环", 48, 16, [&](double u, double v) {
                      double r = 2.25 + wire * cos(tau * v);
                      return Vec3{r * cos(tau * u), r * sin(tau * u), wire * sin(tau * v)};
                  }).rotate({1, 0, 0}, 90);
    // Copy before positioning. Both rings pass through a neighbour's central opening.
    m.copy(link, "月环").material("鎏金").move({0, 0, b + 3.60});
    link.material("乌金").rotate({0, 0, 1}, 90).move({0, 0, b + .40});
}

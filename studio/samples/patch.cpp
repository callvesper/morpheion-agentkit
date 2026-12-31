// Rounded brush profile. Keep the outer band and the area-weighted integral.
// t is physical distance on the original cylinder divided by the support radius.
// At t = c match value, slope and second derivative to (1-t)^4 (1+4t).
double relief(double t, double c) {
    if (t >= 1) return 0;
    if (t >= c) return pow(1 - t, 4) * (1 + 4 * t);
    // Replace t^3 and t^5 inside the core by even powers. The two polynomials
    // also match the respective disc integrals, integral_0^1 f(r)*r dr.
    double x = (t / c) * (t / c);
    double p3 = x * (2 + x * (9 + x * (-4 + x))) / 8;
    double p5 = x * (-2 + x * (27 + x * (36 - 5 * x))) / 56;
    return 1 - 10 * t * t + 20 * pow(c, 3) * p3 - 15 * pow(t, 4) + 4 * pow(c, 5) * p5;
}

void build(Model& m) {
    const double height = m.param("抬高", .6, -1.2, 1.2);
    const double radius = m.param("半径", 5, 2.5, 8);
    const double base = m.param("基面半径", 55, 30, 500);
    const double core = m.param("内区比例", 5. / 6, 0, 1);
    m.patch("弧片", 80, 80, [&](double u, double v) {
         double s = 20 * u - 10, y = 20 * v - 10, a = s / base;
         double r = base + height * relief(hypot(s, y) / radius, core);
         return Vec3{r * sin(a), y, r * cos(a) - base};
     }).material("素瓷");
}

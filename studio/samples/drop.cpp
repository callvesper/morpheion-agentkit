// A closed asymmetric drop. The horizontal offset and the lobes die away
// at the two poles so all meridians end in a common tangent plane.
void build(Model& m) {
    double radius = m.param("半径", 4, 1, 12);
    double height = m.param("高度", 12, 5, 24);
    double bend = m.param("弯量", .7, -1.2, 1.2);
    m.polar("露珠", 48, 32, [&](double u, double v) {
         double t = tau * u, s = pi * (v - .5), z = sin(s), c = cos(s);
         double r = radius * c * (1 - .27 * z) * (1 + .024 * c * c * c * cos(5 * t));
         return Vec3{r * cos(t) + bend * c * c, .8 * r * sin(t), height * z / 2};
     }).material("珍珠");
}

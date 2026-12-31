// The sliding loops lie in the local YZ plane of the cuff. Change the cuff
// radii or the attachment UV and the two loop frames follow automatically.
void build(Model& m) {
    double a = m.param("横半径", 22, 18, 30);
    double b = m.param("纵半径", 16, 14, 20);
    double u0 = m.param("挂位", .75, 0, 1);
    double wall = .7;
    auto& cuff = m.tube("弯镯", 96, 8,
                        [&](double u, double v) {
                            double t = tau * u, h = 2 * v - 1;
                            return Vec3{(a - .14 * h * h) * cos(t), (b - .14 * h * h) * sin(t),
                                        1.5 * sin(3 * t) + 2 * h};
                        })
                     .material("乌金")
                     .thickness(wall);

    auto& ring = m.torus("银游环", 48, 16, [](double u, double v) {
        double r = 2.90 + .35 * cos(tau * v);
        return Vec3{.35 * sin(tau * v), r * cos(tau * u), r * sin(tau * u)};
    });
    auto& twin = m.copy(ring, "金游环");
    ring.material("银线").place(cuff.frame(u0, .5), -wall / 2);
    twin.material("鎏金").place(cuff.frame(std::fmod(u0 + .055, 1.), .5), -wall / 2);
}

// Open U in mm, with two independent planar faces at X = +/- 54.
// One side carries a known V, a jump in curvature, or a smooth parabola.
void build(Model& m) {
    const double side = m.param("侧", 1, -1, 1);
    const double angle = m.param("折角", 0, -10, 10);
    const double jump = m.param("曲率差", 0, -.08, .08);
    const double bend = m.param("底弯", 0, -.02, .02);
    const double shift = m.param("偏移", 0, -10, 10);
    const double along = m.param("沿Z", 0, 0, 1);
    const double slope = tan(angle*tau/720);
    m.patch("量规", 248, 64, [&](double u, double v) {
        double s = 248*u-124, z = 76+64*v;
        double a = std::clamp(s/58.,-1.,1.)*tau/4;
        double x = 54*sin(a), y = -72-54*cos(a)+std::max(0.,std::abs(s)-58.);
        // Continue the displacement around the bend, beyond the test window.
        double tail = std::min(y+72.,0.);
        double t = (along > .5 ? z-108 : y+38-tail+tail/sqrt(1+tail*tail/25))-shift;
        double w = std::clamp((side*s-30)/28,0.,1.);
        double d = slope*std::abs(t) + .25*jump*t*std::abs(t) + .5*bend*t*t;
        return Vec3{x + side*w*w*(3-2*w)*d, y, z};
    }).material("灰模");
}

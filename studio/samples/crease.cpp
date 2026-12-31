// Independent calibration coupon. The healthy graph is a quadratic saddle.
// Move or rotate the defect without changing a single test window.
void build(Model& m) {
    double x0=m.param("横移",1.5,-6,6),y0=m.param("纵移",-2.,-6,6);
    double h=m.param("幅值",.36,-1,1);
    double angle=m.param("旋转",27,-180,180)*pi/180;
    double width=m.param("半宽",1.,.4,3.);
    double length=m.param("半长",1.7,.4,4.);
    m.patch("折痕试片",56,56,[&](double u,double v){
        double x=28*u-14,y=28*v-14;
        double a=((x-x0)*cos(angle)+(y-y0)*sin(angle))/width;
        double b=((y-y0)*cos(angle)-(x-x0)*sin(angle))/length;
        double z=.004*x*x-.003*y*y+.002*x*y;
        return Vec3{x,y,z+h*pow(std::max(0.,1.-a*a-b*b),3)};
    }).material("灰模");
}

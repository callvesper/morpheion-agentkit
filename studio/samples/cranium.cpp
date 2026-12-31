// Neutral craniofacial block in mm. Periodic bicubic surface from the nape
// through the underside of the jaw to the vault. No image, mesh or relief.
namespace cranial {
struct Row {
    Vec3 front, para, chin, cheek, angle, ramus, side;
    double back, occiput;
};
// Sagittal, parasagittal, mental, buccal, gonial, preauricular and lateral
// control curves. Horizontal loops turn back beneath the free chin.
const Row lower[] = {
 {{0,-24,39},{8,-23,39},{16,-20,40},{22,-15,41},{27,-8,42},{30,1,43},{31,11,44},52,48},
 {{0,-24,54},{8,-23,54},{16,-20,55},{23,-15,56},{28,-8,58},{31,1,59},{32,11,61},54,69},
 {{0,-27,68},{9,-26,68},{18,-23,69},{25,-18,70},{30,-10,72},{33,-1,75},{34,10,78},56,87},
 {{0,-38,72},{11,-37,72},{22,-33,73},{29,-26,76},{34,-17,81},{37,-5,86},{39,10,90},59,102},
 {{0,-54,65},{12,-52,67},{24,-46,71},{33,-38,77},{39,-25,86},{43,-9,94},{46,9,101},68,114},
 {{0,-68,59},{12,-65,62},{25,-58,69},{36,-46,78},{44,-33,89},{49,-13,100},{52,8,109},81,128},
 {{0,-78,58.3},{13,-74,61.5},{26,-66,69},{38,-53,81},{47,-37,93},{53,-16,105},{55,8,118},92,141},
 {{0,-81,66},{14,-77,68},{28,-70,75},{40,-58,86},{50,-42,99},{55,-19,111},{58,7,127},99,154},
 {{0,-80,76},{15,-78,77},{30,-73,84},{42,-62,94},{52,-46,106},{58,-21,120},{61,6,136},101,166},
 {{0,-83,88},{16,-81,89},{31,-76,94},{44,-65,104},{54,-49,116},{60,-24,129},{63,6,145},101,178},
 {{0,-86,100},{17,-85,101},{33,-79,105},{46,-69,115},{56,-51,126},{62,-24,139},{65,6,154},100,189},
 {{0,-85,112},{18,-85,113},{34,-81,117},{48,-70,126},{58,-52,137},{64,-24,148},{67,6,163},97,199},
 {{0,-84,124},{18,-83,125},{35,-80,129},{49,-70,137},{59,-51,147},{65,-24,157},{68,6,172},93,208},
 {{0,-83,137},{18,-82,138},{35,-78,142},{49,-68,148},{59,-50,157},{66,-24,166},{69,6,181},88,217},
 {{0,-83,149},{18,-82,150},{35,-77,153},{49,-66,158},{60,-49,166},{66,-24,175},{70,6,190},82,225},
 {{0,-85,161},{18,-84,162},{36,-78,164},{50,-66,168},{61,-49,176},{67,-24,184},{70,6,199},76,233},
 {{0,-86,176},{19,-84,177},{36,-77,179},{50,-65,183},{61,-47,189},{68,-22,196},{70,6,208},69,240},
 {{0,-84,192},{19,-81,193},{36,-74,195},{50,-61,199},{61,-43,204},{67,-20,210},{69,6,218},62,246},
 {{0,-79,207},{18,-76,208},{35,-69,210},{49,-56,214},{59,-39,219},{64,-18,224},{65,6,230},54,251},
 {{0,-70,222},{17,-67,223},{33,-60,225},{45,-49,229},{54,-33,233},{58,-15,236},{58,6,240},46,255},
 {{0,-57,236},{15,-55,237},{28,-49,238},{39,-40,241},{46,-27,244},{49,-11,246},{49,6,249},39,258},
 {{0,-42,248},{12,-40,248},{22,-35,249},{30,-28,251},{36,-18,253},{38,-6,254},{37,6,255},32,260},
 {{0,-26,256},{8,-25,256},{15,-22,256},{20,-17,257},{24,-10,258},{25,-2,258},{25,6,259},25,261},
 {{0,-9,261},{4,-8.5,261},{7,-7,261},{9.5,-4,261},{11,-1,261},{12,2,261},{12.5,6,261},19,261}
};
constexpr int last = 5 + int(std::size(lower));
Vec3 guide(int i,int j){
    int k=(j+24)%24-12;
    double t=k*pi/12, s=sin(t), c=cos(t);
    if(i<=4) {
        const double radius[]={-14,0,14,40,40,34};
        double w=radius[i+1], h=i<3?0:i==3?4:18;
        return {w*s,11-1.22*w*c,h};
    }
    if(i==last) return {0,6,262};
    if(i>last) return Vec3{0,12,522}-guide(last-1,j);
    auto& r=lower[i-5];
    if(std::abs(k)<=6){
        Vec3 band[]={r.front,r.para,r.chin,r.cheek,r.angle,r.ramus,r.side};
        Vec3 p=band[std::abs(k)];
        p.x*=k<0?-1:1;
        return p;
    }
    return {r.side.x*s,r.side.y-(r.back-r.side.y)*c,r.side.z+(r.occiput-r.side.z)*c*c};
}
Vec3 cubic(const Vec3* p,double t){
    double a=1-t;
    return (p[0]*(a*a*a)+p[1]*(4-6*t*t+3*t*t*t)+p[2]*(4-6*a*a+3*a*a*a)+p[3]*(t*t*t))/6;
}
double bell(double x){return exp(-x*x);}
}
void build(Model& m){
    using namespace cranial;
    // This generator only exposes a bare portrait without facial relief.
    m.param("粗模",1,1,1);
    m.param("肖像",1,1,1);
    double cheek=m.param("颧颊",0,-6,6);
    double jaw=m.param("下颌",0,-5,5);
    double fullness=m.param("颏宽",0,-4,4);
    double length=m.param("颏长",0,-4,4);
    double depth=m.param("颏前",0,-4,4);
    double support=m.param("面中",0,-5,5);
    double plane=m.param("颊面转向",0,-5,5);
    double drift=m.param("偏侧",0,-1.5,1.5);
    double chinArc=m.param("颏弧",0,0,4.5);
    double taper=m.param("下颊收束",0,-3,3);
    double breadth=m.param("面宽支撑",0,-3,9);
    double temple=m.param("颞弧",0,0,1);
    double roundness=m.param("颅弧",0,0,1);
    double crown=m.param("颅顶",0,-10,10);
    double nape=m.param("颈宽",0,-4,4);
    m.polar("头坯",144,112,[&](double u,double v){
        double phi=tau*(u-.5);
        double ring=12+(phi-.28*sin(phi))*12/pi;
        double row=last*(v-.041*sin(tau*(v-.5)));
        int i=std::min(int(row),last-1),j=int(ring);
        Vec3 rows[4];
        for(int a=0;a<4;++a){
            Vec3 cols[4];
            for(int b=0;b<4;++b)cols[b]=guide(i+a-1,j+b-1);
            rows[a]=cubic(cols,ring-j);
        }
        Vec3 p=cubic(rows,row-i);
        double h=p.z,face=smooth((12-p.y)/47)*smooth((row-6)/4);
        double chin=face*bell((h-62)/20);
        p.x*=1+smooth((row-6)/4)*(cheek*bell((h-132)/28)/64+jaw*bell((h-103)/16)/51)
            +taper*bell((h-80)/15)*smooth((row-6)/3)/36+fullness*chin/24+nape*smooth((10-row)/5)/32;
        p.z+=crown*smooth((h-174)/88)-length*chin;
        p.y-=depth*chin+support*face*bell((h-128)/31);
        p.y+=plane*face*bell((h-73)/25)*bell((std::abs(p.x)-25)/17)*smooth(std::abs(p.x)/19);
        // Lift the shoulders of the chin, with a finite radius at the midline.
        double span=sqrt(p.x*p.x+2.8*2.8)-2.8;
        p.z+=chinArc*face*(1-exp(-span/5.5))*exp(-pow(p.x/34,4))*bell((h-65)/24);
        p.x+=drift*smooth((row-5)/4)*bell((h-64)/23);
        // Widen the facial frame from mandible to temple without changing the profile or neck.
        double lateral=smooth((row-7)/4)*smooth((229-h)/77);
        p.x*=1+breadth*lateral*(.82+.18*bell((h-106)/40))/59;
        // Reduce the square corner at the parietal turn; retain a soft temple hollow.
        p.x*=1-temple*(.045*bell((h-205)/29)+.018*bell((h-159)/18))*smooth((h-94)/56);

        // Fit the vault to a common ellipsoid above the brow. Blend by height
        // so that the low occiput and facial meridians retain their own form.
        if(roundness>0 && h>152){
            double w=roundness*smooth((h-152)/57);
            double top=262.-1./3, rz=82.5, cy=7.4;
            double d=(top-h)/rz, rho=sqrt(std::max(0.,d*(2-d)));
            double rx=71.8+.72*(breadth-7.2);
            double r=hypot(p.x/rx,(p.y-6)/93.);
            double factor=r>1e-9?rho/r:0;
            p.x+=w*p.x*(factor-1);
            p.y+=w*(cy+(p.y-6)*factor-p.y);
        }
        return p;
    }).material("灰模");
}

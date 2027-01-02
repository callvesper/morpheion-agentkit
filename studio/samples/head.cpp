// Independent study in mm. Z up, -Y forward. No mesh or image input.
// U=.5 is the sagittal front. U=0/1 joins at the back. V runs neck to crown.
namespace head {
struct Ring {
    double width, front, back, chin, side, nape;
    double portraitBlankOffset = 0;
};
// Cubic uniform B-splines. Phantom controls at the poles give flat end tangents.
// A ring bends below the mandible: the front is allowed to turn back in Z.
constexpr Ring guide[] = {
    {-16, 29, -5,   0,   0,   0},
    {  0, 12, 12,   0,   0,   0},
    { 16, -5, 29,   0,   0,   0},
    { 39,-29, 55,   0,   0,   0},
    { 41,-30, 57,   3,   3,   3},
    { 36,-26, 54,  18,  19,  21},
    { 33,-23, 53,  42,  45,  51},
    { 34,-25, 54,  60,  69,  75},
    { 37,-32, 56,  69,  83,  92},
    { 43,-47, 61,  68,  92, 105},
    { 49,-68, 71,  62,  98, 114},
    { 54,-81, 85,  60, 106, 125},
    { 56,-84, 94,  69, 114, 138},
    // Support the lip-to-chin transition on the editable blank only.
    // The analytic portrait carries its own relief and keeps the old guide.
    { 58,-81, 99,  79, 123, 151, -1},
    { 60,-83,101,  90, 132, 164},
    { 63,-82,102, 103, 141, 176},
    { 66,-82,100, 116, 151, 187},
    { 68,-82, 98, 128, 161, 197},
    { 68,-81, 94, 140, 171, 207},
    { 69,-82, 90, 151, 181, 217},
    { 72,-84, 84, 165, 193, 227},
    { 74,-83, 76, 181, 205, 237},
    { 73,-80, 69, 198, 218, 245},
    { 70,-74, 63, 216, 231, 251},
    { 64,-65, 58, 233, 243, 256},
    { 54,-54, 51, 246, 253, 261},
    { 41,-41, 42, 257, 261, 265},
    { 28,-27, 32, 265, 266, 267},
    { 14,-12, 18, 269, 269, 269},
    {  0,  3,  3, 270, 270, 270},
    {-14, 18,-12, 269, 269, 269}
};
Ring profile(double v) {
    constexpr int spans = int(std::size(guide)) - 3;
    double x = spans * v;
    int i = std::min(int(x), spans - 1);
    double t = x - i, a = 1 - t;
    double b[] = {a*a*a, 4-6*t*t+3*t*t*t, 4-6*a*a+3*a*a*a, t*t*t};
    Ring r{};
    for (int k = 0; k < 4; ++k) {
        const Ring& p = guide[i+k];
        double w = b[k]/6;
        r.width += w*p.width;
        r.front += w*p.front;
        r.portraitBlankOffset += w*p.portraitBlankOffset;
        r.back += w*p.back;
        r.chin += w*p.chin;
        r.side += w*p.side;
        r.nape += w*p.nape;
    }
    return r;
}
double bell(double x, double z) { return exp(-x*x-z*z); }
// The study uses shallow almond-shaped relief. No sockets cut into the skull.
// The eye and lip lines are shared by the sculpt and the optional inspection marks.
double eyeLine(double x, double z, double smile) {
    return z - (150.5 + .149*(x-31) + .25*smile);
}

double lipLine(double x, double smile) {
    return 93.3 + smile*(1.55*pow(x/18,2) + .11*x/18) + .20*cos(.40*x);
}

double portrait(double x, double z, double drift, double cheek, double nose, double smile) {
    double d = 0;
    for (int side : {-1,1}) {
        double a = side*x, h = z-.35*side*drift, t = (a-31)/20.6;
        double q = eyeLine(a,h,smile);
        double e = 1 - t*t, lid = smooth((e+.16)/.5);
        double upper = 7.1*e*(1+.09*t), lower = -5.2*e*(1-.09*t);
        // Cheek, orbital bowl and supraorbital arch.
        d += 1.7*bell((a-54)/12,(h-153)/14);
        d += cheek*bell((a-40)/20,(h-126-.20*(a-40))/18);
        d -= 4.6*bell((a-30)/22,q/14);
        d += 2.5*bell((a-31)/23,(h-166-.15*(a-31)+.009*(a-31)*(a-31))/8);
        // Eye dome, rolled margins, tarsal fold and soft integration with the lower cheek.
        d += 4.6*bell((a-31)/18,q/9.4);
        d += lid*(1.10*bell(0,(q-upper-1.3)/2.18)-.65*bell(0,(q-upper+.1)/1.54)
             -.68*bell(0,(q-upper-4.6)/1.72)+.59*bell(0,(q-lower+1.15)/2.15)
             -.50*bell(0,(q-lower-.55)/1.32));
        d -= .54*bell((a-10.4)/3.2,(q+.6)/2.2);
        d -= .54*bell((a-51.6)/3.2,q/2.4);
        d += 2.3*bell((a-8.4)/4.6,(h-113)/4.2);
        d -= .89*bell((a-6.3)/2.8,(h-111.8-.21*(a-6))/1.55);
        d += .45*bell((a-2.5)/1.6,(h-103)/4.8);
        d -= .64*bell((a-18.6)/2.25,(h-94.8)/2.2);
    }
    d += nose*bell(x/7.65,(z-116.2)/8.05) + 6.0*bell(x/6.6,(z-131)/18);
    d += 1.75*bell(x/4.4,(z-112.6)/4.3);
    double line = z-lipLine(x,smile);
    double cupid = 2.1 + .81*(bell((x-4)/2.4,0)+bell((x+4)/2.4,0));
    d += 1.22*bell(x/19,(z-92)/10);
    d += 1.82*bell(x/13.5,(line-cupid)/2.8);
    d += 1.69*bell(x/13.9,(line+3.4)/3.5);
    d -= 1.5*bell(x/17.6,line/1.24);
    d += 1.28*bell(x/22,(z-80)/6.7);
    d += 1.58*bell(x/21,(z-69)/9.8);
    return d;
}
// The helix is an OPEN arc. Integrate a soft strip along short anatomical
// guide curves. Arc-length weights avoid beads where the controls get denser.
struct Ridge {
    struct Node { double u, v, mass; };
    std::vector<Node> path;
    double width;
    Ridge(double w, std::initializer_list<Vec3> points) : width(w) {
        auto a = *points.begin();
        for (auto it=points.begin()+1; it!=points.end(); ++it) {
            Vec3 b = *it;
            double len = hypot(b.x-a.x, b.y-a.y);
            int n = int(std::ceil(len/.85));
            for(int i=0; i<n; ++i) {
                Vec3 p=mix(a,b,(i+.5)/n);
                path.push_back({p.x,p.y,p.z*len/(n*w*sqrt(pi))});
            }
            a=b;
        }
    }
    double operator()(double u,double v) const {
        double sum=0;
        for(auto p:path) {
            double a=(u-p.u)/width,b=(v-p.v)/width;
            if(a*a+b*b<32) sum+=p.mass*bell(a,b);
        }
        return sum;
    }
};

Vec3 auricle(double y, double z) {
    double v=z-133, u=y-3-.215*v;
    if (std::abs(v)>36 || std::abs(u)>25) return {};
    // Each triple is local depth, height and crest amplitude in millimetres.
    static const Ridge helix(3.1,{{-2,2,.1},{-5,5,2.5},{-9,7,3.7},{-10.6,10,4.1},
        {-10,14,4.7},{-8,17,5.3},{-5,19.3,5.7},{0,20.4,6.0},{4,20,6.3},{8,17.5,6.5},
        {10.5,13,6.8},{11.6,8,7.2},{11.5,3,7.1},{10.4,-3,6.7},{8.5,-8.5,5.9},
        {6.7,-13,4.4},{4,-17,2.3},{1,-19,0}});
    static const Ridge stem(2.8,{{-2,-13,.5},{1,-11,2.4},{4,-8,3.6},{5,-4,3.7},
        {4.7,0,3.8},{3,3,3.0},{1,5.5,2.45},{0,9,2.6},{.5,13,1.9},{2,15,0}});
    static const Ridge branch(2.35,{{3,4,.25},{0,6,2.1},{-4,9,2.2},{-6,12,0}});
    double edge=helix(u,v);
    double root=4.1*bell((u-1)/11.9,(v-3)/16.6)+4.25*bell((u-6)/8.8,(v-3)/14.2);
    double lobe=8.6*bell((u-.1)/7.15,(v+17)/7.05);
    double bowl=3.0*bell((u+2.2)/5.7,(v+3.3)/6.9);
    double tragus=3.65*bell((u+8.1)/3.25,(v+4.7)/4.7);
    double notch=1.5*bell((u+4.9)/2.7,(v+10.8)/2.45);
    double anti=2.1*bell((u+.8)/3.4,(v+10.9)/3.);
    double shell=root+lobe+edge+stem(u,v)+branch(u,v)+tragus+anti-notch-bowl;
    double fade=smooth((36-std::abs(v))/8)*smooth((25-std::abs(u))/6);
    return fade*Vec3{shell, -.22*edge-.13*root-.17*lobe, -.13*lobe};
}
} // namespace head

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
Vec3 point(double u, double row) {
    double phi=tau*(u-.5);
    double ring=12+(phi-.28*sin(phi))*12/pi;
    int i=std::min(int(row),last-1),j=int(ring);
    Vec3 rows[4];
    for(int a=0;a<4;++a){
        Vec3 cols[4];
        for(int b=0;b<4;++b)cols[b]=guide(i+a-1,j+b-1);
        rows[a]=cubic(cols,ring-j);
    }
    return cubic(rows,row-i);
}
} // namespace cranial

namespace blank {
// Shared shape controls are evaluated on the continuous surface before
// sampling. Each chart retains its own row spacing and pole positions.
struct Controls {
    double cheek, jaw, fullness, length, depth, support, plane, chinArc, taper;
    double breadth, temple, roundness, crown, follow, nape, jawFollow;
    bool legacyVault;
    double widthScale, heightScale, upper, middle, lower, skullWidth, depthOffset, slope, transition;

    Controls(Model& m, bool active) {
        auto value = [&](const char* key, double lo, double hi, double neutral=0.) {
            if (active) return m.param(key, neutral, lo, hi);
            m.inactive(key, "头坯比例需 model_blockout=1, portrait=1");
            return neutral;
        };
        cheek=value("颧颊",-6,6);
        jaw=value("下颌",-5,5);
        fullness=value("颏宽",-4,4);
        length=value("颏长",-4,4);
        depth=value("颏前",-4,4);
        support=value("面中",-5,5);
        plane=value("颊面转向",-5,5);
        chinArc=value("颏弧",0,4.5);
        taper=value("下颊收束",-3,3);
        breadth=value("面宽支撑",-3,9);
        temple=value("颞弧",0,1);
        roundness=value("颅弧",0,1);
        crown=value("颅顶",-10,10);
        const double profile=value("crown_profile",0,1,1);
        if (profile!=0 && profile!=1)
            throw std::runtime_error("crown_profile 取 0 (legacy) 或 1 (current)");
        legacyVault=profile==0;
        follow=value("crown_follow",0,1,legacyVault ? 0. : .6);
        if (legacyVault && follow!=0)
            throw std::runtime_error("crown_profile=legacy 不支持径向联动，请删去 crown_follow 或设为 0");
        nape=value("颈宽",-4,4);
        jawFollow=value("jaw_follow",0,1);
        widthScale=value("face_width_scale",.88,1.12,1);
        heightScale=value("face_height_scale",.68,1.10,1);
        upper=value("forehead_height",-10,12);
        middle=value("midface_height",-7,7);
        lower=value("lower_face_height",-10,10);
        skullWidth=value("skull_width",-10,12);
        depthOffset=value("head_depth",-12,12);
        slope=value("forehead_slope",-6,6);
        transition=value("contour_blend",0,1);
        // Do not collapse or stretch the full lower face by stacking controls.
        const double shift=102*(heightScale-1)+60*std::max(0.,.90-heightScale)+middle+lower+length;
        if (shift < -28 || shift > 15 || std::abs(middle+lower+length)>15)
            throw std::runtime_error("face_height_scale + midface_height + lower_face_height + chin_length_offset 使颏底累计高差超限，允许 -28 至 15 mm，三项局部高度合计 ±15 mm");
    }

    // Integral of a smoothstep strain ramp. Constant strain over the
    // upper vault avoids concentrating the full height change at mid-arc.
    static double liftWeight(double z, double start, double top) {
        constexpr double span=42;
        const double t=std::clamp((z-start)/span,0.,1.);
        return (span*t*t*t*(1-.5*t)+std::max(0.,z-start-span))/(top-start-span*.5);
    }

    Vec3 vault(Vec3 p, bool cranial) const {
        if ((crown==0 && upper==0) || p.z<=119) return p;
        // Each neutral chart has its own pole and centre. Start sharing
        // strain lower on the occiput, away from the eyes and ear roots.
        const double top=cranial ? 262.-1./3 : 258.;
        const double cy=cranial ? 6+1.4*roundness : 8.5;
        const double rear=smooth((p.y-24)/50);
        const double z=p.z;
        const double delta=crown+upper;
        // Limit outward flare on taller heads. On shortening, follow the
        // fractional loss of height above the temple. Keep the frontal
        // plane more stable than the occiput and the side arc.
        const double strain=delta/(top-158+6*std::max(0.,delta));
        const double start=158-28*rear;
        const double radial=follow*strain*smooth((z-start)/(top-16-start));
        p.x*=1+.85*radial;
        p.y+=(p.y-cy)*radial*(1-.65*smooth(-p.y/63));
        p.z+=crown*liftWeight(z,170-45*rear,top)
            +upper*liftWeight(z,162-43*rear,top);
        return p;
    }

    // Unit displacement with bounded strain. Integrating the entry and
    // exit ramps gives a constant slope of 1/(end-start-ease) in between.
    static double spread(double x, double start, double end, double ease) {
        if (x<=start) return 0;
        if (x>=end) return 1;
        auto integral = [ease](double d) {
            const double t=std::clamp(d/ease,0.,1.);
            return ease*t*t*t*(1-.5*t)+std::max(0.,d-ease);
        };
        return (integral(x-start)-integral(x-end+ease))/(end-start-ease);
    }

    Vec3 apply(Vec3 p, double row, bool cranial, double drift) const {
        using cranial::bell;
        double h=p.z,face=smooth((12-p.y)/47)*smooth((row-6)/4);
        double chin=face*bell((h-62)/20);
        p.x*=1+smooth((row-6)/4)*(cheek*bell((h-132)/28)/64+jaw*bell((h-103)/(cranial ? 16 : 23))/51)
            +taper*bell((h-80)/15)*smooth((row-6)/3)/36+fullness*chin/24+nape*smooth((10-row)/5)/32;
        // Legacy applies the two offsets at their original stages. Replaying
        // them together at the end changes the intervening profile terms.
        if (legacyVault) p.z+=crown*smooth((h-174)/88)-length*chin;
        else p.z-=length*chin;
        p.y-=depth*chin+support*face*bell((h-128)/31);
        p.y+=plane*face*bell((h-73)/25)*bell((std::abs(p.x)-25)/17)*smooth(std::abs(p.x)/19);
        // Lift the shoulders of the chin, with a finite radius at the midline.
        double span=sqrt(p.x*p.x+2.8*2.8)-2.8;
        p.z+=chinArc*face*(1-exp(-span/5.5))*exp(-pow(p.x/34,4))*bell((h-65)/24);
        if (cranial) p.x+=drift*smooth((row-5)/4)*bell((h-64)/23);
        // Widen the facial frame from mandible to temple without changing the profile or neck.
        double lateral=smooth((row-7)/4)*smooth((229-h)/77);
        p.x*=1+breadth*lateral*(.82+.18*bell((h-106)/40))/59;
        // Reduce the square corner at the parietal turn; retain a soft temple hollow.
        p.x*=1-temple*(.045*bell((h-205)/29)+.018*bell((h-159)/18))*smooth((h-94)/56);

        // The cranial chart uses the original ellipsoid fit. The portrait
        // already has an ellipsoid. Vary its lateral and occipital arcs
        // instead of fitting twice or changing the position of its pole.
        if (!cranial) {
            double w=roundness*smooth((h-151)/55);
            p.x*=1+.038*w*bell((h-205)/46);
            p.y+=w*(p.y-3)*.032;
        } else if (roundness>0 && h>152) {
            double w=roundness*smooth((h-152)/57);
            double top=262.-1./3, rz=82.5, cy=7.4;
            double d=(top-h)/rz, rho=sqrt(std::max(0.,d*(2-d)));
            double rx=71.8+.72*(breadth-7.2);
            double r=hypot(p.x/rx,(p.y-6)/93.);
            double factor=r>1e-9?rho/r:0;
            p.x+=w*p.x*(factor-1);
            p.y+=w*(cy+(p.y-6)*factor-p.y);
        }

        if (transition>0 && p.y < -40 && h<126) {
            // Even transverse profiles across the chin. Each row follows a
            // pair of meridians, each column a height from chin to lip.
            constexpr double lateralMM[] = {0,11,20,29};
            constexpr double heightMM[] = {64,77,88,99};
            constexpr double control[4][4] = {
                { 0.50, -0.14, -1.34,  0.28},
                {-2.32,  1.17,  3.46, -0.58},
                { 1.20, -0.05, -2.20,  0.18},
                {-0.40,  0.39,  0.59, -1.53}
            };
            double relief=0;
            for (int i=0; i<4; ++i) {
                const double side = .5*(bell((p.x-lateralMM[i])/12)+bell((p.x+lateralMM[i])/12));
                for (int j=0; j<4; ++j)
                    relief += side*control[i][j]*bell((h-heightMM[j])/12);
            }
            p.y-=transition*smooth((-p.y-40)/29)*smooth((126-h)/12)*relief;
        }
        // Roll the mandibular plane into the cheek over the full side arc.
        // Change both coordinates to avoid leaving a shelf at the lower edge.
        if (transition>0 && !cranial) {
            const double lateral=std::abs(p.x);
            const double turn=transition*smooth((lateral-17)/19)*smooth((row-7)/3)
                *bell((h-85-.5*(lateral-45))/15)*bell((p.y+45)/22);
            p.x-=std::copysign(.45*turn,p.x);
            p.z+=.15*turn;
        }
        // Hold the ear roots and the back of the neck while the face moves.
        // Extend the linear scale through the brow so the tangent is continuous.
        // Ease the vertical change farther back than the width change.
        // A short falloff on the underside hides the jaw behind the neck.
        double front=smooth(-p.y/52)*smooth((row-5)/4);
        double mask=smooth((14-p.y)/64)*smooth((row-4)/4)*smooth((235-h)/65);
        // A short vault ramp produces a hinge just above the outer orbit.
        p.x*=1+(widthScale-1)*front*smooth((235-h)/65) + skullWidth/144*smooth((h-143)/84);
        p.y+=depthOffset*smooth((p.y-16)/69)*smooth((row-5)/6)
             +slope*front*smooth((h-164)/48);
        // For stronger compression pivot the additional scale around Z=104.
        // Share the change between the chin and brow. Spread it under the
        // jaw too, keeping the free chin separate from the front neck.
        const double compact=std::max(0.,.9-heightScale);
        if (compact>0) {
            const double jawMask=smooth((13-p.y)/48)*smooth((row-3)/4);
            mask+=smooth(compact/.12)*smooth((123-h)/28)*(jawMask-mask);
        }
        const double jawY=p.y;
        if (cranial && compact>0)
            p.y-=4.5*compact*face*bell((h-76)/11)*bell(p.x/20);
        if (!cranial && compact>0)
            p.y-=2.4*compact*face*bell((h-80)/11)*bell((std::abs(p.x)-16)/14)*smooth(std::abs(p.x)/12);
        const double lift=(h-164)*(heightScale-1)-60*compact-middle*smooth((164-h)/48);
        const double faceLift=mask*(lift-lower*smooth((116-h)/56));
        p.z+=faceLift + (legacyVault ? upper*smooth((h-164)/82) : 0.);
        // Preserve a round sagittal turn on the shorter cranial chart.
        // Broaden the underside about the tip rather than flattening it.
        if (cranial && compact>0) {
            const double bottom=60+104*(1-heightScale)-60*compact-middle-lower;
            p.y+=1.5*compact*(p.y+80)*bell((p.y+80)/13)*bell(p.x/24)*bell((p.z-bottom)/16);
        }
        if (jawFollow>0 && h<116 && jawY<14) {
            // At a shared height the throat and chin sit on different
            // material rows. Let the throat follow the face first and
            // pick up the local chin adjustment nearer the free edge.
            const double band=smooth((14-jawY)/49);
            const double neck=spread(row,3.1,cranial ? 9.1 : 8.5,1.6);
            const double under=spread(row,4.8,10,1.8);
            // The narrower portrait chin turns earlier and lower. Match
            // its tip gain, releasing the flanks before the cheek turns.
            const double pad=(cranial ? .99 : .90)*bell(p.x/(cranial ? 51 : 26))
                *(1-spread(h,56,97,11));
            const double third=cranial ? smooth((116-h)/56) : 1-spread(h,56,116,15);
            // Match the existing depth falloff for the global scale,
            // including the pivot change on very short faces.
            const double scaleBand=smooth((14-jawY)/(64-15*smooth(compact/.12)));
            const double target=scaleBand*neck*lift-band*(neck*lower*third+under*length*pad);
            const double top=104+12*smooth((-jawY-10)/30);
            const double fade=cranial ? smooth((top-h)/24) : 1-spread(h,top-42,top,14);
            p.z+=jawFollow*fade*(target-(faceLift-length*chin));
        }
        return legacyVault ? p : vault(p,cranial);
    }
};
} // namespace blank

#ifndef MORPHEION_CRANIAL_DEFAULT
#define MORPHEION_CRANIAL_DEFAULT 0
#endif

void build(Model& m) {
    using namespace head;
    // Production study: leave the entire facial relief and both ears to the
    // station. Keep the analytic portrait as an independent regression control.
    const double basis = m.param("head_basis", MORPHEION_CRANIAL_DEFAULT, 0, 1);
    if (basis!=0 && basis!=1) throw std::runtime_error("head_basis 取 0 (肖像) 或 1 (颅面)");
    const double block = m.param("粗模", basis, basis, 1);
    if (block != 0 && block != 1) throw std::runtime_error("粗模取 0 或 1");
    const double jaw = m.param("下颌宽度系数", 1, .90, 1.09);
    const double drift = m.param("偏侧", basis ? 0 : .95, -1.5, 1.5);
    const double role = m.param("肖像", block, basis, 1);
    const char* coarse = "与 model_blockout=1 互斥。粗模请删去该键，改用 sculpt head 的 --mouth-corner、--nose-height 或耳廓控制。生成浮雕用 model_blockout=0, portrait=1";
    const char* portraitOnly = "在 portrait=0 时无效，请设 portrait=1 或删去该键";
    const double lower = role ? m.param("下颊增宽", 7.8, 0, 16) : m.inactive("下颊增宽", portraitOnly);
    const double arch = role ? m.param("颧弓增宽", 3, -2, 9) : m.inactive("颧弓增宽", portraitOnly);
    const double cheek = block ? m.inactive("颧量", coarse) : m.param("颧量", 3.6, 0, 6);
    const double nose = block ? m.inactive("鼻尖", coarse) : m.param("鼻尖", 13, 6, 17);
    const double smile = block || !role ? m.inactive("微笑", block ? coarse : portraitOnly) : m.param("微笑", .95, 0, 1.3);
    const double ear = block || !role ? m.inactive("耳廓", block ? coarse : portraitOnly) : m.param("耳廓", 1, 0, 1);
    const blank::Controls controls(m, block && role==1);
    auto point = [&](double u, double v) {
        if (basis==1) {
            const double row=cranial::last*(v-.041*sin(tau*(v-.5)));
            Vec3 p=cranial::point(u,row);
            // The neutral widths correspond to the portrait defaults.
            const double jawBand=smooth((row-6)/4);
            p.x*=1+jawBand*((jaw-1)*bell((p.z-94)/27,0)
                        +(lower-7.8)*bell((p.z-92)/30,0)/58
                        +(arch-3)*bell((p.z-139)/31,0)/68);
            return controls.apply(p,row,true,drift);
        }
        // Redistribute samples over the face without adding points at either pole.
        // A shallow curved band follows both orbits. It only changes the
        // parameterization, leaving feature depths and outlines to the brush.
        double side = std::abs(u-.5), a = side-.10;
        double orbit = .697 - 5.1*a*a;
        double weight = smooth((.24-side)/.083)*smooth((side-.01)/.052);
        // Keep the analytical relief control on its original material chart.
        v += block*role*weight*(.50*(orbit-v)+.19*(orbit-.691))*smooth((.115-std::abs(v-orbit))/.093);
        v -= role*.064*sin(tau*(v-.5));
        auto r = profile(v);
        double phi = tau*(u-.5), t = phi-(.21+.19*role)*sin(phi)-.022*role*sin(2*phi);
        t += role*.62*sin(t)*cos(t)*bell(cos(t)/.42,0);
        double s = sin(t), c = cos(t);
        double front = c*c*smooth(c/.35), back = c*c*smooth(-c/.35);
        double jawPlane = (.66+.22*role)*front + (.34-.22*role)*smooth(c);
        double z = r.side + jawPlane*(r.chin-r.side) + back*(r.nape-r.side);
        // Round the front of the jaw under the chin instead of flattening the entire ring.
        z += 1.4*front*s*s*bell((v-.36)/.11,0)*smooth(v/.2)*smooth((1-v)/.15);
        double y = .5*((1+c)*r.front+(1-c)*r.back);
        // Only move the lower front. Changing the whole ring would shift the ear fit.
        y += block*role*r.portraitBlankOffset*.5*(1+c)*smooth((-y-35)/28)*smooth((110-z)/14);
        double x = r.width*s;
        // A narrow chin flowing to wider gonial angles. Broaden the facial mask
        // above it and tuck the temple behind the outer orbital rim.
        double mask = smooth(v/.185)*smooth((1-v)/.16);
        double mandible = mask*bell((v-.382)/.104, 0);
        x *= 1 + mandible*(jaw-1-.19*front);
        y -= mask*(17-12*mandible)*s*s*front*bell((v-.53)/.20, 0);
        x -= (1-role)*mask*2.6*s*bell((c-.34)/.32, (z-161)/22);
        // Track the lateral offset through the jaw taper. Both cheek supports
        // must follow the same material on the two sides of an asymmetric head.
        double shift = drift*bell((z-105)/54, (c-.5)/.9)*smooth(v/.2)*smooth((1-v)/.15);
        x += shift;
        if (role>0) {
            // A narrow taper and a short widening band otherwise stack
            // on the same cheek as the vertical spacing decreases.
            const double compact = smooth((.9-controls.heightScale)/.17);
            const double taper = 1-role*mask*((.056-.04*compact)*bell((v-.365)/.12,0) + .12*bell((v-.16)/.095,0)
                                  - .062*bell((z-127)/25,0) + .038*bell((v-.72)/.11,0));
            x *= taper;
            shift *= taper;
            // Hold the chin and orbital landmarks. Change the lower facial mask
            // independently of both the neck radius and the cranial vault.
            // Spread the widening over the jaw-neck turn as the row reaches
            // the back of the jaw. Keep the free anterior chin independent.
            double shoulder = smooth((z-56)/39);
            shoulder += controls.transition*smooth((y+8)/24)*(smooth((z-34)/73)-shoulder);
            // Fade lower cheek width gradually behind the ear, away from the nape.
            double arc = smooth((c+.56)/.72);
            arc += controls.transition*smooth((110-z)/28)*(smooth((c+.72)/1.04)-arc);
            double face = shoulder*smooth((.77-v)/.115)*arc;
            x += role*face*s*(lower*bell((z-92)/(30+7*compact),0)+(1-block)*arch*bell((z-142)/35,0));
            z -= role*mask*front*(3.8*bell((v-.36)/.068,0) + 4.3*bell((v-.305)/.045,0));
            z += role*mask*(2.8*bell((v-.34)/.092,(c-.29)/.5) - 3.4*bell((z-126)/24, (c-.32)/.42));
            z -= role*7.5*smooth((z-173)/95);
            y += role*mask*front*(2.6*bell((v-.38)/.065,0) - 22*s*s*bell((v-.53)/.16,0));
        }
        if (role>0 && z>110) {
            // One smooth vault shared by both temples, the forehead and occiput.
            // A single meridian near the pole keeps all tangents co-planar.
            double cap = smooth((v-.75)/.19);
            double theta = (1-v)*3.25;
            double roof = z + cap*(177+81*cos(theta)-z);
            double height = (roof-177)/(81+64*smooth((177-roof)/50));
            double k = v>=.94 ? sin(theta) : sqrt(std::max(0.,1-height*height));
            double radius = 71.2*k;
            const double vault = role*smooth((z-110)/45);
            x += vault*(radius*s-x);
            shift *= 1-vault;
            double blend = smooth((z-151)/56);
            blend += back*(smooth((z-110)/54)-blend);
            y += role*blend*(8.5-91.5*k*c-14*k*k*s*s*front-y);
            z += role*(roof-z);
        }
        // Apply arch width *after* the vault blend. Otherwise the blend erases
        // the upper half of a wide cheek and digs a trough into the temple.
        double archBand = smooth((z-70)/65)*smooth((226-z)/95);
        double support = .22*std::max(0.,lower-7.8) + 10*std::max(0.,jaw-1);
        // Bridge the two shoulders of the arch into the vault and ramus.
        double bridge = bell((z-139)/23,0) + controls.transition*(
            .19*bell((z-159)/11,0) + .72*bell((z-130)/11,(c-.2)/.45));
        x += block*role*s*smooth(std::abs(s)/.72)*(arch*archBand + support*mask*bridge)*(.72+.23*c);
        // The jaw rotates and recedes below the mouth. On the forward
        // cheek the short central ramp cuts a diagonal hollow, amplified
        // when the lower face is shortened. Extend just this part of the
        // arc, leaving the neck and the outer jaw on the original ramp.
        if (block && role > 0 && z < 107) {
            const double base = role*smooth((v-.22)/.105)*smooth((z-34)/23);
            const double localX = x-shift;
            const double forward = smooth((std::abs(localX)-4)/23)*smooth((-y-48)/21);
            const double jawRamp = smooth((107-z)/34);
            const double cheekRamp = (1-forward)*jawRamp + forward*smooth((107-z)/47);
            const double mid = bell(x/12,0);
            // Support both ends of the chin pad and blend into its flanks
            // without filling the central lip crease. Use pre-rotation XYZ.
            const double pad = .24*bell(localX/14,0)*(bell((z-66)/7,0) + bell((z-79.5)/7,0));
            const double flank = (localX/16)*(localX/16);
            const double brace = .12*controls.transition*(1-smooth((.9-controls.heightScale)/.14));
            const double turn = (.28+brace*bell((z-80)/14,0))*flank*std::exp(1-flank)*bell((z-72)/27,0);
            const double chin = smooth((-y-42)/22)*smooth((104-z)/10)*(pad+turn);
            const double setback = 6.2*bell((y+59)/28,0)*(1-.65*mid);
            // Shortening the lower third already rotates this part of the jaw.
            const double release = .25*controls.transition*smooth(-controls.lower/4)
                *bell((z-75)/12,(std::abs(localX)-23)/14)*smooth((-y-42)/19);
            z -= (1-release)*base*cheekRamp*(1-mid)*.18*(y+53)*bell((y+53)/32,0);
            y += base*(cheekRamp*setback-chin);
        }
        // The ring supporting the lip-to-chin turn continues up the cheek.
        // Its front setback and the mandible taper used to reverse the side
        // tangent near that ring. Blend across guide rows, not a horizontal
        // slice in Z, to follow the jaw all the way to the ear.
        if (block && role > 0) {
            double row = v*(std::size(guide)-3) - 12; // guide[13] at row zero
            double band = role*smooth((6-std::abs(row))/2);
            double lateral = smooth((.86-c)/.33)*smooth((c+.24)/.30);
            x += band*s*lateral*(1.22*bell(row/1.36,0) - .10*bell((row+2)/1.65,0));
            // Rotate the support toward the front outside the central chin pad.
            double anterior = smooth((std::abs(x-shift)-12)/16)*smooth((c-.58)/.30);
            y -= band*anterior*1.14*bell((row+.45)/1.2,0);
        }
        if (!block && c > 0 && v > .31 && v < .84) {
            double d = 0;
            for (int sign : {-1,1}) {
                double a = sign*x, h = z-sign*.55*drift;
                d += cheek*bell((a-40)/22, (h-126-.22*(a-40))/17);
                d -= 5.6*bell((a-29)/20, (h-148-.12*(a-29))/12);
                d += 3.0*bell((a-27)/24, (h-164+.009*(a-24)*(a-24))/8);
                d += 3.8*bell((a-9)/5.5, (h-115)/5);
                d += 2.4*bell((a-28)/14, (h-146+.014*(a-28)*(a-28))/6);
            }
            d += nose*bell(x/10.3, (z-119)/9.6) + 6.8*bell(x/7.6, (z-132)/19);
            d += 3.1*bell(x/22, (z-95)/7) + 2.35*bell(x/17, (z-87)/4.3);
            d -= 1.7*bell(x/19, (z-90-.004*x*x-.32*cos(x/3.2))/2.45);
            if (role>0) d += role*(portrait(x,z,drift,cheek,nose,smile)-d);
            y -= d*smooth(c/.45)*smooth((v-.31)/.08)*smooth((.84-v)/.1);
        }
        // Same skin, no detached outer ear. Coordinates follow the tilt of the helix.
        if (!block && role > 0 && ear > 0) {
            Vec3 relief = auricle(y,z)*(role*ear*mask*smooth((.5-std::abs(c))/.22));
            x += s*relief.x;
            y += relief.y;
            z += relief.z;
        }
        double tendon = bell((c-.49-.37*(.19-v)/.15)/.24, (v-.18)/.1);
        x += 1.7*s*tendon*mask;
        Vec3 p{x,y,z};
        if (block && role==1) return controls.apply(p,v*(std::size(guide)-3),false,drift);
        return p;
    };
    // Compression on the portrait chart crowds several jaw guide rows
    // together. Average the continuous parametrisation before sampling.
    // Fixed UV spans keep both densities identical at shared coordinates.
    // Non-negative binomial weights preserve a constant or affine surface.
    auto shape = [&](double u, double v) {
        const Vec3 p = point(u, v);
        if (basis || controls.heightScale >= .90) return p;
        const double gain = smooth((.90-controls.heightScale)/.16)
            *smooth((.25-std::abs(u-.5))/.087)*smooth((v-.23)/.085)*smooth((.625-v)/.119);
        if (gain == 0) return p;
        constexpr double w[] = {1,2,1};
        Vec3 sum{0,0,0};
        for (int i=0; i<3; ++i)
            for (int j=0; j<3; ++j)
                sum = sum + (i==1 && j==1 ? p : point(u+(i-1)/48., v+(j-1)*3./112.))*(w[i]*w[j]);
        return p + gain*(sum*(1./16)-p);
    };
    // Optional fixtures on the SAME analytic surface. Only the scorer sees
    // these parameters. Width and length below are physical half-spans.
    double mode = m.param("试验", 0, 0, 6);
    if (mode != std::floor(mode)) throw std::runtime_error("试验编号须为整数 0–6");
    if (!mode) {
        for (const char* key : {"中心U", "中心V", "方向", "半宽", "半长", "幅值"})
            m.inactive(key, "需要 experiment=1–6，常规头坯请删去试验参数");
        m.polar("头坯", 144, 112, shape).material("灰模");
        return;
    }
    double u0 = m.param("中心U", .218, 0, 1);
    double v0 = m.param("中心V", .614, .15, .86);
    double angle = m.param("方向", 12, -180, 180)*pi/180;
    double w = m.param("半宽", 9, 2, 24);
    double l = m.param("半长", 27, 4, 36);
    double h = m.param("幅值", .36, .001, 1.5);
    Vec3 p0 = shape(u0,v0);
    Vec3 a = unit(shape(u0+1e-5,v0)-shape(u0-1e-5,v0));
    Vec3 n = unit(cross(a, shape(u0,v0+1e-5)-shape(u0,v0-1e-5)));
    Vec3 across = cos(angle)*a + sin(angle)*cross(n,a), along = cross(n,across);
    m.polar("头坯", 144, 112, [&](double u, double v) {
        Vec3 p = shape(u,v), d = p-p0;
        double x = dot(d,across)/w, y = dot(d,along)/l;
        double r2 = x*x+y*y;
        if (r2 >= 1 || std::abs(dot(d,n)) >= 30) return p;
        double fade = 1-r2;
        double k = fade*fade*fade*smooth((30-std::abs(dot(d,n)))/12);
        // (1) trough (2) offset shelves (3) crease (4) ripple
        // (5) continuous height/slope, opposite quadratic jets (6) intentional ridge
        switch (int(mode)) {
            case 1: k *= -exp(-5*x*x); break;
            case 2: k *= std::tanh(9*x); break;
            case 3: k *= -std::max(0.,1-2.7*std::abs(x)); break;
            case 4: k *= cos(3*pi*x); break;
            case 5: k *= 256./27*x*std::abs(x); break;
            case 6: k *= 1-std::abs(x); break;
        }
        return p+(k*h)*n;
    }).material("灰模");
}

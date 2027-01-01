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

void build(Model& m) {
    using namespace head;
    // Production study: leave the entire facial relief and both ears to the
    // station. Keep the analytic portrait as an independent regression control.
    const double block = m.param("粗模", 0, 0, 1);
    if (block != 0 && block != 1) throw std::runtime_error("粗模取 0 或 1");
    const double jaw = m.param("下颌宽度系数", 1, .90, 1.09);
    const double drift = m.param("偏侧", .95, -1.5, 1.5);
    const double role = m.param("肖像", block, 0, 1);
    const char* coarse = "与 model_blockout=1 互斥。粗模请删去该键，改用 sculpt head 的 --mouth-corner、--nose-height 或耳廓控制。生成浮雕用 model_blockout=0, portrait=1";
    const char* portraitOnly = "在 portrait=0 时无效，请设 portrait=1 或删去该键";
    const double lower = role ? m.param("下颊增宽", 7.8, 0, 16) : m.inactive("下颊增宽", portraitOnly);
    const double arch = role ? m.param("颧弓增宽", 3, -2, 9) : m.inactive("颧弓增宽", portraitOnly);
    const double cheek = block ? m.inactive("颧量", coarse) : m.param("颧量", 3.6, 0, 6);
    const double nose = block ? m.inactive("鼻尖", coarse) : m.param("鼻尖", 13, 6, 17);
    const double smile = block || !role ? m.inactive("微笑", block ? coarse : portraitOnly) : m.param("微笑", .95, 0, 1.3);
    const double ear = block || !role ? m.inactive("耳廓", block ? coarse : portraitOnly) : m.param("耳廓", 1, 0, 1);
    auto shape = [&](double u, double v) {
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
            const double taper = 1-role*mask*(.056*bell((v-.365)/.12,0) + .12*bell((v-.16)/.095,0)
                                  - .062*bell((z-127)/25,0) + .038*bell((v-.72)/.11,0));
            x *= taper;
            shift *= taper;
            // Hold the chin and orbital landmarks. Change the lower facial mask
            // independently of both the neck radius and the cranial vault.
            double face = smooth((z-56)/39)*smooth((.77-v)/.115)*smooth((c+.56)/.72);
            x += role*face*s*(lower*bell((z-92)/30,0)+(1-block)*arch*bell((z-142)/35,0));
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
        x += block*role*s*smooth(std::abs(s)/.72)*(arch*archBand + support*mask*bell((z-139)/23,0))*(.72+.23*c);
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
            const double turn = .28*flank*std::exp(1-flank)*bell((z-72)/27,0);
            const double chin = smooth((-y-42)/22)*smooth((104-z)/10)*(pad+turn);
            const double setback = 6.2*bell((y+59)/28,0)*(1-.65*mid);
            z -= base*cheekRamp*(1-mid)*.18*(y+53)*bell((y+53)/32,0);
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
        return Vec3{x,y,z};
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

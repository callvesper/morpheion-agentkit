// Orthographic, double-sided triangle preview. Camera axes: right, up, toward viewer.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace {
struct V {
    double x, y, z;
    V operator+(V q) const { return {x+q.x,y+q.y,z+q.z}; }
    V operator-(V q) const { return {x-q.x,y-q.y,z-q.z}; }
    V operator*(double s) const { return {x*s,y*s,z*s}; }
    V cross(V q) const { return {y*q.z-z*q.y,z*q.x-x*q.z,x*q.y-y*q.x}; }
    V unit() const {
        double s=x*x+y*y+z*z;
        return s > 1e-36 ? *this * (1/std::sqrt(s)) : V{0,0,0};
    }
};
}

// xyz: n*3 vertices. faces: m*3 indices. out: h*w*4 camera depth + unit normals.
// Only projected input from the fixed Python wrapper is accepted. No file or scene access.
extern "C" int raster_ids(int n, int m, const double* xyz, const int32_t* faces, int w,
                      int h, double pitch, bool smooth, float* out, int32_t* ids) noexcept {
    if (n<=0 || m<=0 || w<=0 || h<=0 || pitch<=0 || !std::isfinite(pitch)) return -1;
    try {
        std::vector<V> p(n), normals(n,V{0,0,0});
        for (int j=0; j<n; ++j) {
            const double* v=xyz+3*j;
            p[j]={v[0]/pitch+.5*(w-1),v[1]/pitch+.5*(h-1),v[2]/pitch};
        }
        for (int j=0; j<m; ++j) {
            auto t=faces+3*j;
            for (int k=0;k<3;++k) if(t[k]<0 || t[k]>=n) return -2;
            if (!smooth) continue;
            V a=p[t[0]],b=p[t[1]],c=p[t[2]], q=(b-a).cross(c-a);
            for (int k=0;k<3;++k) normals[t[k]]=normals[t[k]]+q;
        }
        if(smooth) for (V& a:normals) a=a.unit();
        for(int j=0;j<m;++j) {
            auto t=faces+3*j;
            V a=p[t[0]],b=p[t[1]],c=p[t[2]], u=b-a,v=c-a;
            V normal=u.cross(v);
            if (std::abs(normal.z)<1e-12) continue;
            int x0=int(std::ceil(std::clamp(std::min({a.x,b.x,c.x}),0.,double(w))));
            int x1=int(std::floor(std::clamp(std::max({a.x,b.x,c.x}),-1.,double(w-1))));
            int y0=int(std::ceil(std::clamp(std::min({a.y,b.y,c.y}),0.,double(h))));
            int y1=int(std::floor(std::clamp(std::max({a.y,b.y,c.y}),-1.,double(h-1))));
            const double inv=1/normal.z;
            normal=normal.unit();
            for (int y=y0; y<=y1; ++y) {
                float* line=out+size_t(h-1-y)*w*4;
                for (int x=x0; x<=x1; ++x) {
                    const double l=((x-a.x)*v.y-(y-a.y)*v.x)*inv;
                    const double r=(u.x*(y-a.y)-u.y*(x-a.x))*inv;
                    if (l < -1e-9 || r < -1e-9 || l+r > 1.000000001) continue;
                    float* hit=line+x*4;
                    float z=float((a.z+l*u.z+r*v.z)*pitch);
                    if (z<=hit[0]) continue;
                    V q=normal;
                    if(smooth){
                        q=(normals[t[0]]*(1-l-r)+normals[t[1]]*l+normals[t[2]]*r).unit();
                        if (q.x==0 && q.y==0 && q.z==0) q=normal;
                    }
                    if (q.z<0) q=q*(-1);
                    if(ids) ids[size_t(h-1-y)*w+x]=j;
                    hit[0]=z;hit[1]=q.x;hit[2]=q.y;hit[3]=q.z;
                }
            }
        }
        return 0;
    } catch(...) { return -3; }
}

extern "C" int raster(int n, int m, const double* xyz, const int32_t* faces, int w,
                      int h, double pitch, bool smooth, float* out) noexcept {
    return raster_ids(n,m,xyz,faces,w,h,pitch,smooth,out,nullptr);
}

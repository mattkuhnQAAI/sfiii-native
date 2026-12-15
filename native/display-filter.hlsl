Texture2D<float4> picture:register(t0,space2);
SamplerState picture_sampler:register(s0,space2);
cbuffer Pass:register(b0,space3){float4 sizes;float4 axis_filter;};
struct Input {float4 color:TEXCOORD0;float2 uv:TEXCOORD1;float4 position:SV_Position;};
float4 crt_display(Input input) {
    const int preset=int(axis_filter.w);
    const int2 limit=int2(sizes.xy)-1;
    const int2 pixel=clamp(int2(input.uv*sizes.xy),int2(0,0),limit);
    float3 color=picture.Load(int3(pixel,0)).rgb;
    const float pitch=sizes.w/axis_filter.z;
    const float strength=smoothstep(1.25,2.8,pitch);
    if(strength<=0)return float4(color,1)*input.color;
    // Modulate the original pixels in approximate linear light. Balanced beam
    // and grille gains retain the average light of flat colors.
    const float3 light=color*color;
    const float peak=max(light.r,max(light.g,light.b));
    const float beam=sin(frac(input.uv.y*axis_filter.z)*3.14159265);
    const float scan=preset==1?.10:preset==2?.34:.24;
    const float gain=1+scan*strength*(2*beam*beam-1);
    // Anchor the aperture grille to physical display pixels. Fade it at low
    // output density to avoid strong colored stripes in small windows.
    const float mask=(preset==3?.095:preset==2?.035:0)*smoothstep(2.8,6.0,pitch);
    const int stripe=int(input.position.x)%3;
    const float3 grille=float3(stripe==0,stripe==1,stripe==2);
    const float3 mask_gain=1+mask*(3*grille-1);
    // Use common highlight headroom to avoid clipping color channels separately.
    const float fitted_gain=min(gain,1/max(peak*(1+2*mask),.00001));
    return float4(sqrt(saturate(light*fitted_gain*mask_gain)),1)*input.color;
}
float weight(float x) {
    x=abs(x);
    if(axis_filter.z<.5) { // Catmull-Rom, support [-2,2].
        if(x<1)return (1.5*x-2.5)*x*x+1;
        if(x<2)return ((-.5*x+2.5)*x-4)*x+2;
        return 0;
    }
    if(x<.00001)return 1;
    if(x>=3)return 0;
    const float pi=3.141592653589793;
    return sin(pi*x)*sin(pi*x/3)/(pi*pi*x*x/3);
}
float4 main(Input input):SV_Target {
    if(axis_filter.w>=1)return crt_display(input);
    float2 source=sizes.xy,destination=sizes.zw;
    float2 center=input.uv*source-.5;
    bool horizontal=axis_filter.x>.5;
    float coordinate=horizontal?center.x:center.y;
    float stretch=max(1.0,horizontal?source.x/destination.x:source.y/destination.y);
    float radius=(axis_filter.z<.5?2.0:3.0)*stretch;
    int first=int(ceil(coordinate-radius)),last=int(floor(coordinate+radius));
    float4 sum=0;float total=0;
    [loop]for(int i=first;i<=last;++i) {
        float w=weight((coordinate-i)/stretch);
        int2 at=int2(floor(center+.5));if(horizontal)at.x=i;else at.y=i;
        at=clamp(at,int2(0,0),int2(source)-1);
        sum+=picture.Load(int3(at,0))*w;total+=w;
    }
    return saturate(sum/max(total,.00001))*input.color;
}

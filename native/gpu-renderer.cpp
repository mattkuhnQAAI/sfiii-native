#include "gpu-renderer.h"
#include "gpu-shader.h"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <unordered_map>

namespace sf3 {
static constexpr uint32_t capacity=32*1024*1024;
static constexpr uint32_t tile_size=4;

// Some animated floor tiles have a dotted strip in the last two columns.
// The strip alternates between light and dark independently of the rest of
// the tile. Match its full RGB555 pattern so detail on other edges survives.
static constexpr int floor_dot_column[] = {22,23,22,22,22,22,23,23,22,22,22,22};

static bool has_floor_dots(const HdQuad& quad) {
    const auto& texture = *quad.texture;
    if (texture.w != 24 || texture.h != 24 || (quad.gpu_flags & 0x10F817F) != 0x20028)
        return false;

    const auto& pixels = texture.raw;
    const uint16_t base = pixels[5 * 24 + 22];
    if (!(base & 0x8000) || (base & 31) == 31 || ((base >> 5) & 31) == 31)
        return false;

    // Each entry is the color difference from the common shade, one
    // red step (1) or one red and one green step (33) in RGB555.
    constexpr int delta[] = {33,1,0,0,0,0,33,33,0,0,0,0};
    for (int i = 0; i < 12; ++i) {
        int at = (2 * i + 1) * 24 + floor_dot_column[i];
        if (pixels[at] != base + delta[i]) return false;
    }
    return std::all_of(pixels.begin(), pixels.end(), [](uint16_t value) { return value & 0x8000; });
}

// The 48px animated water tile has one alternating bright or dark texel on every
// odd row. At high resolution those samples form a dashed line across
// adjoining tiles. Require the whole strip and direct, shaded terrain.
static bool has_water_dots(const HdQuad& quad) {
    const auto& t = *quad.texture;
    // Close-up battle water uses the last column of a 32px tile.
    const bool battle = t.w == 32 && quad.gpu_flags == 0x214A8;
    if (t.h != t.w || (!battle && (t.w != 48 || quad.gpu_flags != 0x2142C))) return false;
    const int column = battle ? 31 : 46;
    const auto marker = t.raw[t.w + column];
    // The dark phase shades every other edge pixel according to the
    // preceding water color. Require all 16 pairs, including the last.
    if (battle && marker != 0xFFE7) {
        for (int i = 31; i < 1024; i += 64) {
            const auto water = t.raw[i], shadow = t.raw[i + 32];
            if (water < 0xCC00 || water >= 0xF800 || shadow < 0xC400 ||
                shadow >= 0xDC00 || shadow >> 10 >= water >> 10 ||
                (water & 31) > 6 || (shadow & 31) > 5 ||
                ((water >> 5) & 31) > 18 || ((shadow >> 5) & 31) > 5) return false;
        }
        return true;
    }
    if (!battle && marker != 0xC252 && marker != 0xA54B) return false;
    for (int y = 1; y < t.h; y += 2) {
        const auto at = y * t.w + column;
        if (t.raw[at] != marker || t.raw[at - t.w] == marker ||
            !(t.raw[at - t.w] & 0x8000)) return false;
    }
    return true;
}

static void smooth_floor_dots(uint32_t* pixels, int width) {
    for (int y = 1; y < width; y += 2) {
        int at = y * width + (width == 48 ? 46 : width == 32 ? 31 : floor_dot_column[y / 2]);
        uint32_t above = pixels[at - width];
        uint32_t below = y + 1 == width ? above : pixels[at + width];
        // Average each channel without carrying between packed components.
        pixels[at] = (above & below) + (((above ^ below) & 0x7BDE) >> 1);
    }
}
SDL_Renderer* GpuRenderer::create_renderer(SDL_Window* window) {
    const char* requested=std::getenv("SF3_GPU_BACKEND");
    for(const char* backend:{"vulkan","direct3d12","metal"}) {
        if(requested && *requested && std::strcmp(requested,backend)) continue;
        auto p=SDL_CreateProperties();
        SDL_SetStringProperty(p,SDL_PROP_GPU_DEVICE_CREATE_NAME_STRING,backend);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_SHADERS_SPIRV_BOOLEAN,true);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_SHADERS_MSL_BOOLEAN,true);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_SHADERS_DXIL_BOOLEAN,true);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_DEBUGMODE_BOOLEAN,std::getenv("SF3_GPU_DEBUG")!=nullptr);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_PREFERLOWPOWER_BOOLEAN,std::getenv("SF3_GPU_LOW_POWER")!=nullptr);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_VULKAN_REQUIRE_HARDWARE_ACCELERATION_BOOLEAN,std::getenv("SF3_GPU_ALLOW_SOFTWARE")==nullptr);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_D3D12_ALLOW_FEWER_RESOURCE_SLOTS_BOOLEAN,true);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_FEATURE_CLIP_DISTANCE_BOOLEAN,false);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_FEATURE_DEPTH_CLAMPING_BOOLEAN,false);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_FEATURE_INDIRECT_DRAW_FIRST_INSTANCE_BOOLEAN,false);
        SDL_SetBooleanProperty(p,SDL_PROP_GPU_DEVICE_CREATE_FEATURE_ANISOTROPY_BOOLEAN,false);
        device_=SDL_CreateGPUDeviceWithProperties(p);SDL_DestroyProperties(p);
        if(!device_) continue;
        if(auto* r=SDL_CreateGPURenderer(device_,window)) return r;
        SDL_DestroyGPUDevice(device_);device_=nullptr;
    }
    return nullptr;
}
bool GpuRenderer::upload(const std::vector<uint32_t>& scene,const std::vector<uint32_t>& textures) {
    if(scene.empty() || textures.empty() || scene.size()>UINT32_MAX/4 || textures.size()>UINT32_MAX/4-scene.size())
        return SDL_SetError("Invalid geometry upload size");
    uint32_t first=uint32_t(scene.size()*4),second=uint32_t(textures.size()*4),bytes=first+second;
    if(bytes>transfer_capacity_) {
        SDL_GPUTransferBufferCreateInfo ti{};ti.usage=SDL_GPU_TRANSFERBUFFERUSAGE_UPLOAD;
        ti.size=uint32_t(std::min(uint64_t(UINT32_MAX),std::max(uint64_t(bytes),uint64_t(transfer_capacity_)*2)));
        auto* next=SDL_CreateGPUTransferBuffer(device_,&ti);if(!next)return false;
        if(transfer_)SDL_ReleaseGPUTransferBuffer(device_,transfer_);
        transfer_=next;transfer_capacity_=ti.size;
    }
    // Cycle the backing memory while earlier frames are in flight. Both scene
    // metadata and source texels share one staging allocation and submission.
    auto* data=SDL_MapGPUTransferBuffer(device_,transfer_,true);if(!data)return false;
    std::memcpy(data,scene.data(),first);std::memcpy(static_cast<uint8_t*>(data)+first,textures.data(),second);
    SDL_UnmapGPUTransferBuffer(device_,transfer_);
    auto* command=SDL_AcquireGPUCommandBuffer(device_);
    if(!command)return false;
    auto* copy=SDL_BeginGPUCopyPass(command);
    if(!copy){SDL_CancelGPUCommandBuffer(command);return false;}
    SDL_GPUTransferBufferLocation from{transfer_,0};SDL_GPUBufferRegion to{scene_,0,first};
    SDL_UploadToGPUBuffer(copy,&from,&to,true);
    from.offset=first;to={textures_,0,second};
    SDL_UploadToGPUBuffer(copy,&from,&to,true);SDL_EndGPUCopyPass(copy);
    return SDL_SubmitGPUCommandBuffer(command);
}
bool GpuRenderer::initialize(SDL_Renderer* renderer,const std::string& dir) {
    renderer_=renderer;
    if(!device_ || SDL_GetGPURendererDevice(renderer)!=device_)return SDL_SetError("GPU shader renderer unavailable");
    FragmentShader code;if(!code.read(device_,dir,"geometry"))return false;
    SDL_GPUShaderCreateInfo si{};si.code=code.bytes.data();si.code_size=code.bytes.size();si.entrypoint=code.entry;si.format=code.format;
    si.stage=SDL_GPU_SHADERSTAGE_FRAGMENT;si.num_samplers=1;si.num_storage_buffers=2;si.num_uniform_buffers=1;
    shader_=SDL_CreateGPUShader(device_,&si);if(!shader_)return false;
    SDL_GPUBufferCreateInfo bi{};bi.usage=SDL_GPU_BUFFERUSAGE_GRAPHICS_STORAGE_READ;bi.size=capacity;
    scene_=SDL_CreateGPUBuffer(device_,&bi);textures_=SDL_CreateGPUBuffer(device_,&bi);
    if(!scene_ || !textures_){release();return false;}
    SDL_GPUBuffer* buffers[]={scene_,textures_};SDL_GPURenderStateCreateInfo ri{};
    ri.fragment_shader=shader_;ri.num_storage_buffers=2;ri.storage_buffers=buffers;
    state_=SDL_CreateGPURenderState(renderer,&ri);
    white_=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_STATIC,1,1);
    if(!state_ || !white_){release();return false;}
    const uint32_t white=0xFFFFFFFF;SDL_UpdateTexture(white_,nullptr,&white,4);SDL_SetTextureBlendMode(white_,SDL_BLENDMODE_NONE);
    if(const char* path=SDL_getenv("SF3_SURFACE_MATERIALS"))
        load_surface_materials(std::filesystem::u8path(path));
    return true;
}
bool GpuRenderer::load_surface_materials(const std::filesystem::path& file) {
    std::ifstream list(file);
    std::unordered_set<uint64_t> materials;
    uint64_t fingerprint;
    while(list>>std::hex>>fingerprint)materials.insert(fingerprint);
    surface_materials((list.eof() && !list.bad())?std::move(materials):std::unordered_set<uint64_t>{});
    return has_surface_materials();
}
SDL_Texture* GpuRenderer::render(const Frame& f,int scale) {
    if(!ready() || (scale!=1 && scale!=2 && scale!=4 && scale!=5 && scale!=9) || f.w<1 || f.h<1 || f.w>1024 || f.h>512 || f.px.size()!=size_t(f.w)*f.h)return nullptr;
    // Original stays exact. SSAA adds two samples per axis at enhanced settings,
    // then resolves on the GPU to the requested internal dimensions.
    int samples=scale>1?sample_axis_:1;
    const int max_side=int(SDL_GetNumberProperty(SDL_GetRendererProperties(renderer_),SDL_PROP_RENDERER_MAX_TEXTURE_SIZE_NUMBER,8192));
    if(samples>1 && (f.w*scale*samples>max_side || f.h*scale*samples>max_side ||
       uint64_t(f.w)*f.h*scale*scale*samples*samples>40000000))samples=1;
    if(active_sample_axis_!=samples){last_scene_.clear();resolved_valid_=false;active_sample_axis_=samples;}
    const int output_width=f.w*scale,output_height=f.h*scale;
    scale*=samples;
    const int width=f.w*scale,height=f.h*scale;
    if(width!=width_ || height!=height_) {
        last_scene_.clear();last_textures_.clear();
        if(output_)SDL_DestroyTexture(output_);
        if(filtered_)SDL_DestroyTexture(filtered_);filtered_=nullptr;filtered_valid_=false;
        output_=SDL_CreateTexture(renderer_,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,width,height);
        if(!output_)return nullptr;
        width_=width;height_=height;SDL_SetTextureBlendMode(output_,SDL_BLENDMODE_NONE);SDL_SetTextureScaleMode(output_,SDL_SCALEMODE_LINEAR);
    }
    if(samples==1 && resolved_){SDL_DestroyTexture(resolved_);resolved_=nullptr;resolved_valid_=false;}
    if(samples>1) {
        float rw=0,rh=0;if(resolved_)SDL_GetTextureSize(resolved_,&rw,&rh);
        if(int(rw)!=output_width || int(rh)!=output_height) {
            if(resolved_)SDL_DestroyTexture(resolved_);
            resolved_=SDL_CreateTexture(renderer_,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,output_width,output_height);
            resolved_valid_=false;last_scene_.clear();
            if(!resolved_)return nullptr;
            SDL_SetTextureBlendMode(resolved_,SDL_BLENDMODE_NONE);SDL_SetTextureScaleMode(resolved_,SDL_SCALEMODE_LINEAR);
        }
    }
    const bool geometry=f.hd && f.hd->composition.size()==f.px.size();
    const size_t count=geometry?f.hd->quads.size():0;
    const uint32_t columns=(f.w+tile_size-1)/tile_size,rows=(f.h+tile_size-1)/tile_size,pixels=uint32_t(f.px.size());
    const uint32_t quad_at=12+pixels*12,bin_at=quad_at+uint32_t(count)*40,index_at=bin_at+columns*rows*2;
    if(uint64_t(index_at)*4>capacity){SDL_SetError("GPU geometry scene exceeds buffer capacity");return nullptr;}
    std::vector<uint32_t> data(index_at),tex(1,0);
    std::vector<std::vector<uint32_t>> bins(columns*rows);
    size_t bin_entries=0;
    data[0]=f.w;data[1]=f.h;data[2]=scale;data[3]=uint32_t(count);data[4]=12;data[5]=quad_at;
    data[6]=bin_at;data[7]=index_at;data[8]=columns;
    data[9]=f.origin_x;data[10]=tile_size;
    for(uint32_t i=0;i<pixels;++i) {
        const auto at=12+i*12;data[at]=f.px[i];data[at+3]=0x100;
        if(geometry) {
            const auto& e=f.hd->composition[i];data[at+1]=e.absent;data[at+2]=e.constant;data[at+3]=e.mode;data[at+4]=e.ratio;
            for(int c=0;c<3;++c)data[at+5+c]=uint32_t(e.offset[c]);data[at+8]=e.owner;
            // VDP2 explicitly releases opaque folds beneath weighted fog.
            // Mark only owners with a compositable center sample, so a fold
            // at the edge of another scene stays confined to the wide columns.
            if((e.mode==4 || e.mode==6) && e.owner && e.owner<=count &&
               (f.hd->quads[e.owner-1].gpu_flags&0x2000000u))
                data[quad_at+(e.owner-1)*40+38]=1;
            if(f.rotation && scale>1)data[at+9]=e.rotation;
            data[at+10]=e.rotation_second;data[at+11]=e.rotation_effect;
        }
    }
    // End codes terminate a source row. Resolve the two directions once per
    // texture/mode, rather than scanning that row for every output fragment.
    std::unordered_map<const HdTexture*,std::unordered_map<unsigned,uint32_t>> textures;
    for(uint32_t i=0;i<count;++i) {
        const auto& q=f.hd->quads[i];const auto at=quad_at+i*40;
        data[at+25]=0xFFFFFFFF;
        const bool folded=(q.gpu_flags&0x2000000u)!=0;
        if((!q.gpu_eligible && !folded) || !q.texture || q.texture->raw.size()!=size_t(q.texture->w)*q.texture->h)continue;
        // Dimmed terrain and native-only folds retain the original center.
        if((folded && !data[at+38]) || (q.gpu_flags&3u)==2u) {
            if(!f.origin_x)continue;
            bool outside=false;
            for(int k=0;k<8;k+=2) outside|=q.xy[k]<0 || q.xy[k]>=f.native_w;
            if(!outside)continue;
            data[at+35]=f.native_w;
        }
        const bool smooth_edge = scale > 1 && (has_water_dots(q) || has_floor_dots(q));
        unsigned mode=(q.hflip?1u:0u)|(q.gpu_flags&0x80?2u:0u)|(smooth_edge?4u:0u);
        auto [it,added]=textures[q.texture.get()].emplace(mode,uint32_t(tex.size()));
        if(added) {
            const auto base=tex.size();tex.insert(tex.end(),q.texture->raw.begin(),q.texture->raw.end());
            if(smooth_edge) smooth_floor_dots(tex.data()+base,q.texture->w);
            if(!(mode&2))for(int y=0;y<q.texture->h;++y) {
                unsigned ends=0;
                for(int x=0;x<q.texture->w;++x) {
                    const int column=q.hflip?q.texture->w-1-x:x;auto& value=tex[base+y*q.texture->w+column];
                    if(value==0x7FFF)++ends;
                    if(value==0x7FFF || ends>=2)value=0x2000000;
                }
            }
        }
        float xy[8];std::copy(q.xy,q.xy+8,xy);
        if((q.gpu_flags>>16&15)<2) {
            const float dx=xy[2]>=xy[0]?0.5f:-0.5f,dy=xy[7]>=xy[1]?0.5f:-0.5f;
            for(int v=0;v<4;++v){xy[v*2]+=(v==1 || v==2)?dx:-dx;xy[v*2+1]+=(v>=2)?dy:-dy;}
        }
        std::memcpy(data.data()+at,xy,32);std::memcpy(data.data()+at+8,q.shade,48);
        data[at+20]=q.hflip;data[at+21]=q.vflip;data[at+22]=it->second;data[at+23]=q.texture->w;data[at+24]=q.texture->h;data[at+25]=q.gpu_flags;
        // Distorted sprites also draw characters and UI; require a map material
        // match and direct color before allowing the shader to interpolate.
        data[at+36]=surface_filter_ && scale>1 && ((q.gpu_flags>>16)&15)==2 &&
                    !(q.gpu_flags&0x1000043u) && surface_materials_.count(q.texture->fingerprint);
        data[at+37]=smooth_edge;
        for(int k=0;k<6;++k)data[at+26+k]=uint32_t(q.clip[k]);
        if(f.origin_x) {
            if(q.clip[0]>=f.native_w-1) {data[at+32]=uint32_t(-f.origin_x);data[at+26]=f.w-f.origin_x-1;}
            if(q.clip[2]==0 && q.clip[4]>=f.native_w-1) {data[at+28]=uint32_t(-f.origin_x);data[at+30]=f.w-f.origin_x-1;}
        }
        float minx=xy[0],maxx=xy[0],miny=xy[1],maxy=xy[1];
        for(int k=1;k<4;++k){minx=std::min(minx,xy[2*k]);maxx=std::max(maxx,xy[2*k]);miny=std::min(miny,xy[2*k+1]);maxy=std::max(maxy,xy[2*k+1]);}
        data[at+33]=uint32_t(std::clamp((maxx-minx)*(maxy-miny),1.0f,1000000.0f));
        minx+=f.origin_x;maxx+=f.origin_x;
        if(maxx<-.5f || maxy<-.5f || minx>f.w || miny>f.h)continue;
        const int x0=std::clamp(int(std::floor((minx-1)/tile_size)),0,int(columns)-1),x1=std::clamp(int(std::floor((maxx+1)/tile_size)),0,int(columns)-1);
        const int y0=std::clamp(int(std::floor((miny-1)/tile_size)),0,int(rows)-1),y1=std::clamp(int(std::floor((maxy+1)/tile_size)),0,int(rows)-1);
        for(int y=y0;y<=y1;++y)for(int x=x0;x<=x1;++x){
            if((uint64_t(index_at)+bin_entries+1)*4>capacity){SDL_SetError("GPU geometry scene exceeds buffer capacity");return nullptr;}
            bins[y*columns+x].push_back(i);++bin_entries;
        }
    }
    for(uint32_t i=0;i<bins.size();++i) {
        data[bin_at+2*i]=uint32_t(data.size());data[bin_at+2*i+1]=uint32_t(bins[i].size());
        data.insert(data.end(),bins[i].begin(),bins[i].end());
    }
    if(f.hd && f.origin_x && f.hd->palette_composition.size()==f.px.size()) {
        const uint32_t base=uint32_t(data.size());data.resize(data.size()+size_t(pixels)*12);
        for(uint32_t i=0;i<pixels;++i) {
            const auto& e=f.hd->palette_composition[i];const auto at=base+i*12;
            data[at]=f.px[i];data[at+1]=e.absent;data[at+2]=e.constant;data[at+3]=e.mode;data[at+4]=e.ratio;
            for(int c=0;c<3;++c)data[at+5+c]=uint32_t(e.offset[c]);
            data[at+8]=e.owner;data[at+9]=e.rotation;data[at+10]=e.rotation_second;data[at+11]=e.rotation_effect;
        }
        for(uint32_t i=0;i<count;++i)if(f.hd->quads[i].gpu_flags&0x1000000u) {
            data[quad_at+i*40+34]=base;data[quad_at+i*40+35]=f.native_w;
        }
    }
    if(f.rotation && scale>1 && f.rotation->rows.size()==size_t(f.h+1)*4 &&
       f.rotation->vram.size()==0x20000 && f.rotation->palette.size()==2048) {
        const auto& r=*f.rotation;const uint32_t base=uint32_t(data.size());data[11]=base;
        data.resize(base+40+r.rows.size());data[base]=base+8;data[base+1]=base+40;
        data[base+2]=uint32_t(tex.size());tex.insert(tex.end(),r.vram.begin(),r.vram.end());
        data[base+3]=uint32_t(tex.size());tex.insert(tex.end(),r.palette.begin(),r.palette.end());data[base+4]=f.h;
        for(int i=0;i<3;++i)data[base+5+i]=uint32_t(r.offset[i]);
        std::copy(r.descriptor,r.descriptor+32,data.begin()+base+8);
        std::memcpy(data.data()+base+40,r.rows.data(),r.rows.size()*sizeof(float));
    }
    if(data.size()*4>capacity || tex.size()*4>capacity){SDL_SetError("GPU geometry scene exceeds buffer capacity");return nullptr;}
    // Exact packed inputs include pixels, clipping, effects, geometry, source
    // texels and dimensions. Repeated fields can reuse the completed picture.
    if(data==last_scene_ && tex==last_textures_) {++cache_hits_;return resolved_valid_?resolved_:filtered_valid_?filtered_:output_;}
    if(!SDL_FlushRenderer(renderer_) || !upload(data,tex))return nullptr;
    auto* previous=SDL_GetRenderTarget(renderer_);
    if(!SDL_SetRenderTarget(renderer_,output_))return nullptr;
    const uint32_t normal_pass[4]={0,0,0,0},effects_pass[4]={uint32_t(aa_?1:0)|uint32_t(ray_shadows_?2:0),0,0,0};
    if(!SDL_SetGPURenderStateFragmentUniforms(state_,0,normal_pass,sizeof normal_pass)) {
        SDL_SetRenderTarget(renderer_,previous);return nullptr;
    }
    SDL_SetGPURenderState(renderer_,state_);
    bool ok=SDL_RenderTexture(renderer_,white_,nullptr,nullptr);
    SDL_SetGPURenderState(renderer_,nullptr);SDL_SetRenderTarget(renderer_,previous);
    filtered_valid_=false;
    if(ok && (aa_ || ray_shadows_)) {
        if(!filtered_) {
            filtered_=SDL_CreateTexture(renderer_,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,width,height);
            if(filtered_){SDL_SetTextureBlendMode(filtered_,SDL_BLENDMODE_NONE);SDL_SetTextureScaleMode(filtered_,SDL_SCALEMODE_LINEAR);}
        }
        if(filtered_ && SDL_SetRenderTarget(renderer_,filtered_) &&
           SDL_SetGPURenderStateFragmentUniforms(state_,0,effects_pass,sizeof effects_pass)) {
            SDL_SetGPURenderState(renderer_,state_);
            filtered_valid_=SDL_RenderTexture(renderer_,output_,nullptr,nullptr);
        }
        SDL_SetGPURenderState(renderer_,nullptr);SDL_SetRenderTarget(renderer_,previous);
        if(!filtered_valid_){SDL_Log("GPU presentation effects unavailable: %s; original picture retained",SDL_GetError());aa_=false;ray_shadows_=false;}
    }
    resolved_valid_=false;
    if(ok && samples>1) {
        if(SDL_SetRenderTarget(renderer_,resolved_)) {
            // At exactly 2:1 this linear sample averages the four source texels.
            auto* source=filtered_valid_?filtered_:output_;SDL_SetTextureScaleMode(source,SDL_SCALEMODE_LINEAR);
            resolved_valid_=SDL_RenderTexture(renderer_,source,nullptr,nullptr);
        }
        SDL_SetRenderTarget(renderer_,previous);ok=resolved_valid_;
    }
    if(ok) {last_scene_=std::move(data);last_textures_=std::move(tex);++submissions_;}
    return ok?(resolved_valid_?resolved_:filtered_valid_?filtered_:output_):nullptr;
}
bool GpuRenderer::capture(Frame& f) {
    if(!output_ || !SDL_FlushRenderer(renderer_))return false;
    auto* previous=SDL_GetRenderTarget(renderer_);if(!SDL_SetRenderTarget(renderer_,resolved_valid_?resolved_:filtered_valid_?filtered_:output_))return false;
    auto* surface=SDL_RenderReadPixels(renderer_,nullptr);SDL_SetRenderTarget(renderer_,previous);if(!surface)return false;
    auto* rgb=SDL_ConvertSurface(surface,SDL_PIXELFORMAT_XRGB8888);SDL_DestroySurface(surface);if(!rgb)return false;
    f.w=rgb->w;f.h=rgb->h;f.hd.reset();f.px.resize(size_t(f.w)*f.h);
    for(int y=0;y<f.h;++y)std::memcpy(f.px.data()+y*f.w,(uint8_t*)rgb->pixels+y*rgb->pitch,f.w*4);
    for(auto& p:f.px)p&=0xFFFFFF;SDL_DestroySurface(rgb);return true;
}
bool GpuRenderer::wait(){return device_ && SDL_WaitForGPUIdle(device_);}
void GpuRenderer::release(){if(renderer_)SDL_FlushRenderer(renderer_);if(state_)SDL_DestroyGPURenderState(state_);if(white_)SDL_DestroyTexture(white_);if(output_)SDL_DestroyTexture(output_);if(filtered_)SDL_DestroyTexture(filtered_);if(resolved_)SDL_DestroyTexture(resolved_);if(device_){if(scene_)SDL_ReleaseGPUBuffer(device_,scene_);if(textures_)SDL_ReleaseGPUBuffer(device_,textures_);if(shader_)SDL_ReleaseGPUShader(device_,shader_);if(transfer_)SDL_ReleaseGPUTransferBuffer(device_,transfer_);}transfer_=nullptr;transfer_capacity_=0;state_=nullptr;white_=output_=filtered_=resolved_=nullptr;filtered_valid_=resolved_valid_=false;scene_=textures_=nullptr;shader_=nullptr;width_=height_=0;last_scene_.clear();last_textures_.clear();submissions_=cache_hits_=0;active_sample_axis_=1;}
void GpuRenderer::destroy_device(){if(device_)SDL_DestroyGPUDevice(device_);device_=nullptr;}
}
#include <fstream>

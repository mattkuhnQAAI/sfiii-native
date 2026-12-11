// Original-texture GPU geometry rendering. No replacement-art pack.
#pragma once
#include "video.h"
#include <SDL3/SDL.h>
#include <SDL3/SDL_gpu.h>
#include <filesystem>
#include <string>
#include <unordered_set>
namespace sf3 {
class GpuRenderer {
    SDL_GPUDevice* device_=nullptr;
    SDL_Renderer* renderer_=nullptr;
    SDL_GPUBuffer *scene_=nullptr,*textures_=nullptr;
    SDL_GPUTransferBuffer* transfer_=nullptr;
    uint32_t transfer_capacity_=0;
    SDL_GPUShader* shader_=nullptr;
    SDL_GPURenderState* state_=nullptr;
    SDL_Texture *white_=nullptr,*output_=nullptr,*filtered_=nullptr,*resolved_=nullptr;
    bool aa_=false,ray_shadows_=false,filtered_valid_=false;
    bool resolved_valid_=false;
    int sample_axis_=1,active_sample_axis_=1;
    int width_=0,height_=0;
    std::vector<uint32_t> last_scene_,last_textures_;
    std::unordered_set<uint64_t> surface_materials_;
    bool surface_filter_=true;
    uint64_t submissions_=0,cache_hits_=0;
    bool upload(const std::vector<uint32_t>&,const std::vector<uint32_t>&);
public:
    SDL_Renderer* create_renderer(SDL_Window*);
    bool initialize(SDL_Renderer*,const std::string& shader_dir);
    SDL_Texture* render(const Frame&,int scale);
    bool load_surface_materials(const std::filesystem::path& file);
    bool has_surface_materials()const{return !surface_materials_.empty();}
    void surface_filter(bool enabled) {
        if(surface_filter_!=enabled){surface_filter_=enabled;last_scene_.clear();}
    }
    void surface_materials(std::unordered_set<uint64_t> materials) {
        surface_materials_=std::move(materials);
        last_scene_.clear();
    }
    void supersampling(int axis) {axis=axis==2?2:1;if(sample_axis_!=axis){sample_axis_=axis;resolved_valid_=false;last_scene_.clear();}}
    int supersampling()const{return sample_axis_;}
    int active_supersampling()const{return active_sample_axis_;}
    void antialiasing(bool enabled) {if(aa_!=enabled){aa_=enabled;filtered_valid_=false;last_scene_.clear();}}
    bool antialiasing()const{return aa_;}
    void ray_shadows(bool enabled) {if(ray_shadows_!=enabled){ray_shadows_=enabled;filtered_valid_=false;last_scene_.clear();}}
    bool ray_shadows()const{return ray_shadows_;}
    bool capture(Frame&);
    bool wait();
    uint64_t submissions()const{return submissions_;}
    uint64_t cache_hits()const{return cache_hits_;}
    bool ready()const{return state_!=nullptr;}
    const char* backend()const{return device_?SDL_GetGPUDeviceDriver(device_):"none";}
    const char* adapter()const{return device_?SDL_GetStringProperty(SDL_GetGPUDeviceProperties(device_),SDL_PROP_GPU_DEVICE_NAME_STRING,"unknown"):"none";}
    void release();
    void destroy_device();
};
}

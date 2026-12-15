// Invented pixel patterns exercise actual SDL filtering; no game data.
#include "image-scaler.h"
#include "gpu-renderer.h"
#include <cstdio>
#include <cstring>
#include <vector>

int main(int argc,char** argv) {
    const bool gpu=argc==2 && std::strcmp(argv[1],"--gpu")==0;
    if(!SDL_Init(SDL_INIT_VIDEO))return 2;
    auto* window=SDL_CreateWindow("Image scaling tests",64,64,SDL_WINDOW_HIDDEN);
    sf3::GpuRenderer backend;
    auto* renderer=gpu?backend.create_renderer(window):SDL_CreateRenderer(window,nullptr);
    if(!renderer){std::printf("Renderer unavailable: %s\n",SDL_GetError());return 3;}
    auto* source=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_STATIC,2,2);
    auto* overlay=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_STATIC,2,2);
    auto* output=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,7,7);
    const uint32_t pixels[]={0xFF000000,0xFFFFFFFF,0xFF000000,0xFFFFFFFF};
    const uint32_t art[]={0x8000FF00,0,0x8000FF00,0};
    if(!source || !overlay || !output || !SDL_UpdateTexture(source,nullptr,pixels,8) || !SDL_UpdateTexture(overlay,nullptr,art,8))return 4;
    SDL_SetTextureBlendMode(source,SDL_BLENDMODE_NONE);SDL_SetTextureBlendMode(overlay,SDL_BLENDMODE_BLEND);
    sf3::ImageScaler scaler;
    auto read=[&]() {
        auto* surface=SDL_RenderReadPixels(renderer,nullptr);if(!surface)return std::vector<uint32_t>{};
        auto* rgb=SDL_ConvertSurface(surface,SDL_PIXELFORMAT_ARGB8888);SDL_DestroySurface(surface);
        if(!rgb)return std::vector<uint32_t>{};
        std::vector<uint32_t> result(rgb->w*rgb->h);
        for(int y=0;y<rgb->h;++y)std::memcpy(result.data()+y*rgb->w,static_cast<uint8_t*>(rgb->pixels)+y*rgb->pitch,rgb->w*4);
        SDL_DestroySurface(rgb);return result;
    };
    std::vector<std::vector<uint32_t>> samples;
    for(auto mode:{sf3::ImageFilter::Nearest,sf3::ImageFilter::Bilinear,sf3::ImageFilter::IntegerSmooth}) {
        SDL_SetRenderTarget(renderer,output);SDL_SetRenderDrawColor(renderer,255,0,255,255);SDL_RenderClear(renderer);
        if(!scaler.draw(renderer,source,nullptr,{1,1,5,5},mode) || SDL_GetRenderTarget(renderer)!=output)return 5;
        samples.push_back(read());if(samples.back().size()!=49)return 6;
        for(int y=0;y<7;++y)for(int x=0;x<7;++x)
            if((x==0 || y==0 || x==6 || y==6) && (samples.back()[y*7+x]&0xFFFFFF)!=0xFF00FF)return 7;
        std::printf("mode %d:",int(mode));for(int x=1;x<=5;++x)std::printf(" %u",(samples.back()[3*7+x]>>16)&255);std::puts("");
    }
    auto red=[&](int mode,int x){return int(samples[mode][3*7+1+x]>>16&255);};
    if(red(0,1)!=0 || red(0,3)!=255)return 8;
    if(red(1,1)<10 || red(1,1)>45 || red(1,3)<210 || red(1,3)>245)return 9;
    if(red(2,1)>3 || red(2,3)<252 || red(2,2)<120 || red(2,2)>135)return 10;
    if(scaler.intermediate_width()!=4 || scaler.intermediate_height()!=4)return 11;
    if(!scaler.draw(renderer,source,overlay,{1,1,5,5},sf3::ImageFilter::IntegerSmooth))return 12;
    auto blended=read();if(blended.size()!=49 || ((blended[3*7+1]>>8)&255)<120 || (blended[3*7+1]&255)>3)return 13;
    // An integer enlargement stays crisp; downsampling releases its scratch target.
    if(!scaler.draw(renderer,source,nullptr,{1,1,4,4},sf3::ImageFilter::IntegerSmooth))return 14;
    if(!scaler.draw(renderer,source,nullptr,{1,1,1,1},sf3::ImageFilter::IntegerSmooth) || scaler.intermediate_width()!=0)return 15;
    if(scaler.draw(renderer,source,nullptr,{0,0,0,5},sf3::ImageFilter::Nearest))return 16;
    std::vector<uint32_t> cubic;
    if(gpu)for(auto mode:{sf3::ImageFilter::Bicubic,sf3::ImageFilter::Lanczos}) {
        SDL_RenderClear(renderer);
        if(!scaler.draw(renderer,source,nullptr,{1,1,5,5},mode)) {std::printf("%s\n",SDL_GetError());return 17;}
        auto sharp=read();if(sharp.size()!=49 || SDL_GetRenderTarget(renderer)!=output)return 18;
        for(int y=0;y<7;++y)for(int x=0;x<7;++x)
            if((x==0 || y==0 || x==6 || y==6) && (sharp[y*7+x]&0xFFFFFF)!=0xFF00FF)return 27;
        const auto center=(sharp[3*7+3]>>16)&255;
        if(center<125 || center>130 || (sharp[3*7+1]&0xFFFFFF)!=0 || (sharp[3*7+5]&0xFFFFFF)!=0xFFFFFF)return 19;
        if(sharp==samples[0] || sharp==samples[1])return 20;
        if(mode==sf3::ImageFilter::Bicubic)cubic=sharp;else if(sharp==cubic)return 28;
        if(!scaler.draw(renderer,source,overlay,{1,1,5,5},mode))return 21;
        auto art=read();if(art.size()!=49 || ((art[3*7+1]>>8)&255)<100)return 22;
        const uint32_t constant[4]={0xFF123456,0xFF123456,0xFF123456,0xFF123456};
        SDL_UpdateTexture(source,nullptr,constant,8);
        if(!scaler.draw(renderer,source,nullptr,{1,1,5,5},mode))return 23;
        auto flat=read();for(int y=1;y<6;++y)for(int x=1;x<6;++x)if((flat[y*7+x]&0xFFFFFF)!=0x123456)return 24;
        SDL_UpdateTexture(source,nullptr,pixels,8);
        if(!scaler.draw(renderer,source,nullptr,{1,1,1,1},mode))return 25;
        auto small=read();if(((small[1*7+1]>>16)&255)<125 || ((small[1*7+1]>>16)&255)>130)return 26;
    }
    if(gpu) {
        auto* crt_target=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,26,26);
        const uint32_t gray[]={0xFFC0C0C0,0xFFC0C0C0,0xFFC0C0C0,0xFFC0C0C0};
        if(!crt_target || !SDL_UpdateTexture(source,nullptr,gray,8) || !SDL_SetRenderTarget(renderer,crt_target))return 29;
        std::vector<std::vector<uint32_t>> presets;
        for(auto preset:{sf3::CrtPreset::Off,sf3::CrtPreset::Soft,sf3::CrtPreset::Strong,sf3::CrtPreset::Pvm,sf3::CrtPreset::Off}) {
            SDL_SetRenderDrawColor(renderer,255,0,255,255);SDL_RenderClear(renderer);
            if(!scaler.draw(renderer,source,nullptr,{1,1,24,24},sf3::ImageFilter::Nearest,preset,4) ||
               SDL_GetRenderTarget(renderer)!=crt_target)return 30;
            presets.push_back(read());
            if(presets.back().size()!=26*26)return 31;
            for(int y=0;y<26;++y)for(int x=0;x<26;++x)
                if((x==0 || x==25 || y==0 || y==25) && (presets.back()[y*26+x]&0xFFFFFF)!=0xFF00FF)return 32;
        }
        for(size_t i=0;i<4;++i)for(size_t j=i+1;j<4;++j)if(presets[i]==presets[j])return 33;
        if(presets.front()!=presets.back())return 34;
        // Attenuation and gain should balance over complete scanline and grille
        // periods in the midtones, with no color channel favored.
        for(size_t mode:{1u,2u,3u})for(int shift:{0,8,16}) {
            int energy=0;
            for(int y=1;y<25;++y)for(int x=1;x<25;++x) {
                const int channel=(presets[mode][y*26+x]>>shift)&255;
                energy+=channel*channel;
            }
            if(std::abs(double(energy)/(24*24)-192*192)>600)return 38;
        }
        const auto& pvm=presets[3];
        if(pvm[3*26+2]==pvm[3*26+3] || pvm[3*26+2]!=pvm[3*26+5] ||
           pvm[3*26+2]!=pvm[9*26+2] || pvm[3*26+2]==pvm[1*26+2])return 35;
        if(!scaler.draw(renderer,source,nullptr,{1,1,4,4},sf3::ImageFilter::Lanczos,sf3::CrtPreset::Pvm,4))return 36;
        const auto small=read();
        for(int y=1;y<5;++y)for(int x=1;x<5;++x)if((small[y*26+x]&0xFFFFFF)!=0xC0C0C0)return 37;
        SDL_SetRenderTarget(renderer,output);SDL_DestroyTexture(crt_target);
        std::puts("PASS: CRT presets, physical RGB grille, source scanline phase and exact Off restore");
    }
    scaler.release();SDL_SetRenderTarget(renderer,nullptr);
    SDL_DestroyTexture(output);SDL_DestroyTexture(overlay);SDL_DestroyTexture(source);
    SDL_DestroyRenderer(renderer);backend.destroy_device();SDL_DestroyWindow(window);SDL_Quit();
    std::puts(gpu?"PASS: five GPU filters, alpha overlay, constant preservation, bounds, target restoration and minification":"PASS: three SDL filters, alpha overlay, bounds, target restoration and minification");
    return 0;
}

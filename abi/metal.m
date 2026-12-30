#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include "internal.h"

static id<MTLDevice> gpu;

bool find_gpu(char *description, size_t size) {
    @autoreleasepool {
        gpu = MTLCreateSystemDefaultDevice();
        if (gpu) strlcpy(description, gpu.name.UTF8String, size);
        return gpu != nil;
    }
}

void describe_gpu(struct transcribe_device_info *info) {
    uint64_t total = gpu.recommendedMaxWorkingSetSize, used = gpu.currentAllocatedSize;
    info->device_type = gpu.hasUnifiedMemory ? TRANSCRIBE_DEVICE_TYPE_IGPU : TRANSCRIBE_DEVICE_TYPE_GPU;
    info->memory_total = total;
    info->memory_free = used < total ? total - used : 0;
}

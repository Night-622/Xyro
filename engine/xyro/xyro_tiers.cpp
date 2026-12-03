#include "xyro_tiers.h"

#include "ggml-backend-impl.h"
#include "ggml-backend.h"

#include <windows.h>

#include <atomic>
#include <cstdio>
#include <cstring>
#include <mutex>

static std::atomic<size_t> g_locked{0};
static std::atomic<size_t> g_unlocked{0};

size_t xyro_pinned_locked_bytes() { return g_locked.load(); }
size_t xyro_pinned_unlocked_bytes() { return g_unlocked.load(); }

// --- XYRO_PINNED buffers: CPU memory locked in RAM ------------------------------------------------------

struct pinned_buffer {
    void * data;
    size_t size;
    bool locked;
};

static bool lock_pages(void * p, size_t size) {
    // VirtualLock is limited by the working-set minimum: raise it by this buffer first
    SIZE_T mn = 0, mx = 0;
    DWORD flags = 0;
    HANDLE self = GetCurrentProcess();
    if (GetProcessWorkingSetSizeEx(self, &mn, &mx, &flags)) {
        SIZE_T new_min = mn + size + (64ull << 20);
        SIZE_T new_max = mx > new_min + (256ull << 20) ? mx : new_min + (256ull << 20);
        SetProcessWorkingSetSizeEx(self, new_min, new_max, QUOTA_LIMITS_HARDWS_MIN_DISABLE | QUOTA_LIMITS_HARDWS_MAX_DISABLE);
    }
    return VirtualLock(p, size) != 0;
}

static void pinned_free_buffer(ggml_backend_buffer_t buffer) {
    auto * pb = (pinned_buffer *) buffer->context;
    if (pb->locked) {
        VirtualUnlock(pb->data, pb->size);
        g_locked -= pb->size;
    } else {
        g_unlocked -= pb->size;
    }
    VirtualFree(pb->data, 0, MEM_RELEASE);
    delete pb;
}

static void * pinned_get_base(ggml_backend_buffer_t buffer) {
    return ((pinned_buffer *) buffer->context)->data;
}

static void pinned_memset_tensor(ggml_backend_buffer_t, ggml_tensor * tensor, uint8_t value, size_t offset, size_t size) {
    std::memset((char *) tensor->data + offset, value, size);
}

static void pinned_set_tensor(ggml_backend_buffer_t, ggml_tensor * tensor, const void * data, size_t offset, size_t size) {
    std::memcpy((char *) tensor->data + offset, data, size);
}

static void pinned_get_tensor(ggml_backend_buffer_t, const ggml_tensor * tensor, void * data, size_t offset, size_t size) {
    std::memcpy(data, (const char *) tensor->data + offset, size);
}

static bool pinned_cpy_tensor(ggml_backend_buffer_t, const ggml_tensor * src, ggml_tensor * dst) {
    if (src->buffer && ggml_backend_buffer_is_host(src->buffer)) {
        std::memcpy(dst->data, src->data, ggml_nbytes(src));
        return true;
    }
    return false;
}

static void pinned_clear(ggml_backend_buffer_t buffer, uint8_t value) {
    auto * pb = (pinned_buffer *) buffer->context;
    std::memset(pb->data, value, pb->size);
}

static const ggml_backend_buffer_i pinned_buffer_iface = {
    /* .free_buffer   = */ pinned_free_buffer,
    /* .get_base      = */ pinned_get_base,
    /* .init_tensor   = */ nullptr,
    /* .memset_tensor = */ pinned_memset_tensor,
    /* .set_tensor    = */ pinned_set_tensor,
    /* .get_tensor    = */ pinned_get_tensor,
    /* .set_tensor_2d = */ nullptr,
    /* .get_tensor_2d = */ nullptr,
    /* .cpy_tensor    = */ pinned_cpy_tensor,
    /* .clear         = */ pinned_clear,
    /* .reset         = */ nullptr,
    /* .set_tensor_n  = */ nullptr,
    /* .get_tensor_n  = */ nullptr,
    /* .cpy_tensor_n  = */ nullptr,
};

static const char * pinned_buft_name(ggml_backend_buffer_type_t) { return "XYRO_PINNED"; }

static ggml_backend_buffer_t pinned_alloc_buffer(ggml_backend_buffer_type_t buft, size_t size) {
    size = size ? size : 1;
    void * p = VirtualAlloc(nullptr, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (p == nullptr) {
        std::fprintf(stderr, "xyro: could not allocate %zu MiB of pinned memory\n", size >> 20);
        return nullptr;
    }
    auto * pb = new pinned_buffer{p, size, lock_pages(p, size)};
    if (pb->locked) {
        g_locked += size;
    } else {
        g_unlocked += size;
        static std::once_flag warned;
        std::call_once(warned, [size] {
            std::fprintf(stderr, "xyro: warning: Windows refused to lock %zu MiB in RAM; it stays in normal memory\n", size >> 20);
        });
    }
    return ggml_backend_buffer_init(buft, pinned_buffer_iface, pb, size);
}

static size_t pinned_get_alignment(ggml_backend_buffer_type_t) { return 64; }
static bool pinned_is_host(ggml_backend_buffer_type_t) { return true; }

// --- the XYRO device and its (idle) backend ---------------------------------------------------------------

static ggml_backend_device g_device;
static ggml_backend_reg g_reg;

static ggml_backend_buffer_type g_pinned_buft = {
    /* .iface   = */ {
        /* .get_name         = */ pinned_buft_name,
        /* .alloc_buffer     = */ pinned_alloc_buffer,
        /* .alloc_buffer_n   = */ nullptr,
        /* .get_alignment    = */ pinned_get_alignment,
        /* .get_max_size     = */ nullptr,
        /* .get_alloc_size   = */ nullptr,
        /* .get_alloc_size_n = */ nullptr,
        /* .is_host          = */ pinned_is_host,
    },
    /* .device  = */ &g_device,
    /* .context = */ nullptr,
};

ggml_backend_buffer_type_t xyro_pinned_buffer_type() { return &g_pinned_buft; }

static const char * backend_name(ggml_backend_t) { return "XYRO"; }
static void backend_free(ggml_backend_t backend) { delete backend; }
static enum ggml_status backend_graph_compute(ggml_backend_t, ggml_cgraph *) {
    return GGML_STATUS_FAILED;   // never used: the device supports no ops
}

static ggml_guid_t backend_guid() {
    static ggml_guid guid = {0x78, 0x79, 0x72, 0x6f, 0x2d, 0x74, 0x69, 0x65, 0x72, 0x73, 0x2d, 0x76, 0x30, 0x2e, 0x31, 0x00};
    return &guid;
}

static const ggml_backend_i backend_iface = {
    /* .get_name            = */ backend_name,
    /* .free                = */ backend_free,
    /* .set_tensor_async    = */ nullptr,
    /* .get_tensor_async    = */ nullptr,
    /* .set_tensor_2d_async = */ nullptr,
    /* .get_tensor_2d_async = */ nullptr,
    /* .cpy_tensor_async    = */ nullptr,
    /* .synchronize         = */ nullptr,
    /* .graph_plan_create   = */ nullptr,
    /* .graph_plan_free     = */ nullptr,
    /* .graph_plan_update   = */ nullptr,
    /* .graph_plan_compute  = */ nullptr,
    /* .graph_compute       = */ backend_graph_compute,
    /* .event_record        = */ nullptr,
    /* .event_wait          = */ nullptr,
    /* .graph_optimize      = */ nullptr,
};

static const char * dev_name(ggml_backend_dev_t) { return "XYRO"; }
static const char * dev_description(ggml_backend_dev_t) { return "Xyro memory tiers (pinned RAM)"; }

static void dev_memory(ggml_backend_dev_t, size_t * free, size_t * total) {
    MEMORYSTATUSEX ms = {sizeof(ms)};
    GlobalMemoryStatusEx(&ms);
    *free = (size_t) ms.ullAvailPhys;
    *total = (size_t) ms.ullTotalPhys;
}

static enum ggml_backend_dev_type dev_type(ggml_backend_dev_t) { return GGML_BACKEND_DEVICE_TYPE_ACCEL; }

static void dev_props(ggml_backend_dev_t dev, ggml_backend_dev_props * props) {
    std::memset(props, 0, sizeof(*props));
    props->name = dev_name(dev);
    props->description = dev_description(dev);
    props->type = dev_type(dev);
    dev_memory(dev, &props->memory_free, &props->memory_total);
}

static ggml_backend_t dev_init_backend(ggml_backend_dev_t dev, const char *) {
    return new ggml_backend{backend_guid(), backend_iface, dev, nullptr};
}

static ggml_backend_buffer_type_t dev_buffer_type(ggml_backend_dev_t) { return &g_pinned_buft; }
static bool dev_supports_op(ggml_backend_dev_t, const ggml_tensor *) { return false; }
static bool dev_supports_buft(ggml_backend_dev_t, ggml_backend_buffer_type_t buft) { return buft == &g_pinned_buft; }

static const ggml_backend_device_i device_iface = {
    /* .get_name             = */ dev_name,
    /* .get_description      = */ dev_description,
    /* .get_memory           = */ dev_memory,
    /* .get_type             = */ dev_type,
    /* .get_props            = */ dev_props,
    /* .init_backend         = */ dev_init_backend,
    /* .get_buffer_type      = */ dev_buffer_type,
    /* .get_host_buffer_type = */ nullptr,
    /* .buffer_from_host_ptr = */ nullptr,
    /* .supports_op          = */ dev_supports_op,
    /* .supports_buft        = */ dev_supports_buft,
    /* .offload_op           = */ nullptr,
    /* .event_new            = */ nullptr,
    /* .event_free           = */ nullptr,
    /* .event_synchronize    = */ nullptr,
};

static const char * reg_name(ggml_backend_reg_t) { return "XYRO"; }
static size_t reg_device_count(ggml_backend_reg_t) { return 1; }
static ggml_backend_dev_t reg_device(ggml_backend_reg_t, size_t) { return &g_device; }
static void * reg_proc_address(ggml_backend_reg_t, const char *) { return nullptr; }

static const ggml_backend_reg_i reg_iface = {
    /* .get_name         = */ reg_name,
    /* .get_device_count = */ reg_device_count,
    /* .get_device       = */ reg_device,
    /* .get_proc_address = */ reg_proc_address,
};

void xyro_register() {
    static std::once_flag once;
    std::call_once(once, [] {
        ggml_backend_load_all();                  // the real backends first, so ours is listed after them
        g_reg = {GGML_BACKEND_API_VERSION, reg_iface, nullptr};
        g_device = {device_iface, &g_reg, nullptr};
        ggml_backend_register(&g_reg);
    });
}

/* SPDX-License-Identifier: GPL-2.0-or-later */
/* VIRT-007: PCI enumeration and opt-in synthetic discovery. */
#include "qemu/osdep.h"
#include "hw/core/qdev-properties.h"
#include "hw/pci/pci_device.h"
#include "qemu/bswap.h"
#include "qemu/log.h"
#include "qemu/module.h"
#include "qemu/units.h"
#include "qapi/error.h"
#include "system/memory.h"
#include "robin-discovery-data.h"

typedef struct RobinPciStub {
    PCIDevice parent_obj;
    MemoryRegion bars[4];
    bool discovery;
    bool bad_checksum;
    bool bad_ipds_checksum;
    bool bad_ipds_bounds;
    bool index_valid;
    bool index_hi_valid;
    uint32_t index;
    uint32_t index_hi;
} RobinPciStub;

static MemTxResult robin_reject_read(void *opaque, hwaddr addr,
                                    uint64_t *value, unsigned size,
                                    MemTxAttrs attrs)
{
    *value = UINT64_MAX;
    return MEMTX_ERROR;
}

static MemTxResult robin_reject_write(void *opaque, hwaddr addr,
                                     uint64_t value, unsigned size,
                                     MemTxAttrs attrs)
{
    return MEMTX_ERROR;
}

static const MemoryRegionOps robin_bar_ops = {
    .read_with_attrs = robin_reject_read,
    .write_with_attrs = robin_reject_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid = {
        .min_access_size = 1,
        .max_access_size = 8,
    },
};

static uint32_t robin_discovery_word(RobinPciStub *stub, uint32_t offset)
{
    uint32_t value = ldl_le_p(robin_discovery + offset);
    const RobinDiscoveryPatch *patches = NULL;
    size_t count = 0;

    if (stub->bad_checksum && offset == 8) {
        return value ^ 1;
    }
    if (stub->bad_ipds_checksum) {
        patches = robin_ipds_bad_checksum;
        count = ARRAY_SIZE(robin_ipds_bad_checksum);
    } else if (stub->bad_ipds_bounds) {
        patches = robin_ipds_bad_bounds;
        count = ARRAY_SIZE(robin_ipds_bad_bounds);
    }
    for (size_t i = 0; i < count; i++) {
        if (patches[i].offset == offset) {
            return value ^ patches[i].mask;
        }
    }
    return value;
}

static MemTxResult robin_discovery_read(void *opaque, hwaddr addr,
                                       uint64_t *value, unsigned size,
                                       MemTxAttrs attrs)
{
    RobinPciStub *stub = opaque;
    uint64_t pos;

    switch (addr) {
    case ROBIN_READY_OFFSET:
        *value = ROBIN_READY_VALUE;
        return MEMTX_OK;
    case ROBIN_SIZE_OFFSET:
        *value = ROBIN_SIZE_MIB;
        return MEMTX_OK;
    case ROBIN_MM_DATA:
        if (stub->index_valid && stub->index_hi_valid) {
            pos = ((uint64_t)stub->index_hi << 31) | stub->index;
            if (pos >= ROBIN_DISCOVERY_START &&
                pos - ROBIN_DISCOVERY_START <= sizeof(robin_discovery) - 4) {
                *value = robin_discovery_word(stub, pos - ROBIN_DISCOVERY_START);
                return MEMTX_OK;
            }
            qemu_log_mask(LOG_GUEST_ERROR,
                          "robin-pci-stub: refused indexed read 0x%" PRIx64 "\n",
                          pos);
        }
        break;
    default:
        qemu_log_mask(LOG_GUEST_ERROR,
                      "robin-pci-stub: refused BAR5 read 0x%" HWADDR_PRIx "\n",
                      addr);
        break;
    }
    return robin_reject_read(opaque, addr, value, size, attrs);
}

static MemTxResult robin_discovery_write(void *opaque, hwaddr addr,
                                        uint64_t value, unsigned size,
                                        MemTxAttrs attrs)
{
    RobinPciStub *stub = opaque;

    if (addr == ROBIN_MM_INDEX && (value & ROBIN_READ_ENABLE) &&
        !(value & 3)) {
        stub->index = value & (ROBIN_READ_ENABLE - 1);
        stub->index_valid = true;
        return MEMTX_OK;
    }
    if (addr == ROBIN_MM_INDEX_HI && value == (ROBIN_DISCOVERY_START >> 31)) {
        stub->index_hi = value;
        stub->index_hi_valid = true;
        return MEMTX_OK;
    }
    return MEMTX_ERROR;
}

static const MemoryRegionOps robin_discovery_ops = {
    .read_with_attrs = robin_discovery_read,
    .write_with_attrs = robin_discovery_write,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid = { .min_access_size = 4, .max_access_size = 4 },
    .impl = { .min_access_size = 4, .max_access_size = 4 },
};

static void robin_pci_reset(DeviceState *dev)
{
    RobinPciStub *stub = (RobinPciStub *)dev;

    stub->index_valid = false;
    stub->index_hi_valid = false;
}

static void robin_pci_realize(PCIDevice *dev, Error **errp)
{
    RobinPciStub *stub = (RobinPciStub *)dev;
    const int prefetch64 = PCI_BASE_ADDRESS_MEM_TYPE_64 |
                           PCI_BASE_ADDRESS_MEM_PREFETCH;
    static const struct {
        int index;
        uint64_t size;
        const char *name;
    } bars[] = {
        { 0, 256 * MiB, "robin-bar0" },
        { 2, 2 * MiB, "robin-bar2" },
        { 4, 256, "robin-bar4" },
        { 5, 512 * KiB, "robin-bar5" },
    };
    const int types[] = {
        prefetch64, prefetch64, PCI_BASE_ADDRESS_SPACE_IO,
        PCI_BASE_ADDRESS_SPACE_MEMORY,
    };

    unsigned faults = stub->bad_checksum + stub->bad_ipds_checksum +
                      stub->bad_ipds_bounds;
    if (faults > 1 || (faults && !stub->discovery)) {
        error_setg(errp, "select at most one fault with discovery enabled");
        return;
    }

    for (size_t i = 0; i < ARRAY_SIZE(bars); i++) {
        const MemoryRegionOps *ops = stub->discovery && bars[i].index == 5 ?
                                     &robin_discovery_ops : &robin_bar_ops;
        memory_region_init_io(&stub->bars[i], OBJECT(dev), ops, stub,
                              bars[i].name, bars[i].size);
        pci_register_bar(dev, bars[i].index, types[i], &stub->bars[i]);
    }
}

static const Property robin_pci_properties[] = {
    DEFINE_PROP_BOOL("discovery", RobinPciStub, discovery, false),
    DEFINE_PROP_BOOL("discovery-bad-checksum", RobinPciStub, bad_checksum, false),
    DEFINE_PROP_BOOL("discovery-bad-ipds-checksum", RobinPciStub, bad_ipds_checksum, false),
    DEFINE_PROP_BOOL("discovery-bad-ipds-bounds", RobinPciStub, bad_ipds_bounds, false),
};

static void robin_pci_class_init(ObjectClass *klass, const void *data)
{
    DeviceClass *dc = DEVICE_CLASS(klass);
    PCIDeviceClass *k = PCI_DEVICE_CLASS(klass);

    k->realize = robin_pci_realize;
    k->vendor_id = 0x1002;
    k->device_id = 0x13fe;
    k->subsystem_vendor_id = 0x1022;
    k->subsystem_id = 0x0000;
    k->revision = 0x00;
    k->class_id = PCI_CLASS_DISPLAY_VGA;
    dc->desc = "Robin PCI stub (AMDGPU stays disabled)";
    device_class_set_props(dc, robin_pci_properties);
    device_class_set_legacy_reset(dc, robin_pci_reset);
}

static const TypeInfo robin_pci_info = {
    .name = "robin-pci-stub",
    .parent = TYPE_PCI_DEVICE,
    .instance_size = sizeof(RobinPciStub),
    .class_init = robin_pci_class_init,
    .interfaces = (const InterfaceInfo[]) {
        { INTERFACE_CONVENTIONAL_PCI_DEVICE },
        { },
    },
};

static void robin_pci_register_types(void)
{
    type_register_static(&robin_pci_info);
}

type_init(robin_pci_register_types)

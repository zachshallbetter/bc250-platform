/* SPDX-License-Identifier: GPL-2.0-or-later */
/* VIRT-007: PCI enumeration only, based on the unit A acquisition record. */
#include "qemu/osdep.h"
#include "hw/pci/pci_device.h"
#include "qemu/module.h"
#include "qemu/units.h"
#include "system/memory.h"

typedef struct RobinPciStub {
    PCIDevice parent_obj;
    MemoryRegion bars[4];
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

    for (size_t i = 0; i < ARRAY_SIZE(bars); i++) {
        memory_region_init_io(&stub->bars[i], OBJECT(dev), &robin_bar_ops,
                              NULL, bars[i].name, bars[i].size);
        pci_register_bar(dev, bars[i].index, types[i], &stub->bars[i]);
    }
}

static void robin_pci_class_init(ObjectClass *klass, const void *data)
{
    PCIDeviceClass *k = PCI_DEVICE_CLASS(klass);

    k->realize = robin_pci_realize;
    k->vendor_id = 0x1002;
    k->device_id = 0x13fe;
    k->subsystem_vendor_id = 0x1022;
    k->subsystem_id = 0x0000;
    k->revision = 0x00;
    k->class_id = PCI_CLASS_DISPLAY_VGA;
    DEVICE_CLASS(klass)->desc = "Robin PCI enumeration stub (AMDGPU stays disabled)";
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

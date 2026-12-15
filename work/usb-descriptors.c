#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdio.h>
#include <string.h>

static unsigned read_request(IOUSBDeviceInterface320 **device, const char *name,
                             UInt8 request_type, UInt8 request, UInt16 value, UInt16 index,
                             UInt16 length, UInt8 *bytes) {
    IOUSBDevRequestTO transfer = {
        .bmRequestType = request_type,
        .bRequest = request,
        .wValue = value,
        .wIndex = index,
        .wLength = length,
        .pData = bytes,
        .noDataTimeout = 750,
        .completionTimeout = 1500,
    };
    IOReturn status = (*device)->DeviceRequestTO(device, &transfer);
    printf("%s: ", name);
    if (status != kIOReturnSuccess) {
        printf("0x%08x\n", status);
        return 0;
    }
    for (unsigned i = 0; i < transfer.wLenDone; i++)
        printf("%02x ", bytes[i]);
    putchar('\n');
    return transfer.wLenDone;
}

static unsigned read_control(IOUSBDeviceInterface320 **device, const char *name,
                             UInt8 request, UInt16 value, UInt16 index,
                             UInt16 length, UInt8 *bytes) {
    return read_request(device, name, 0x80, request, value, index, length, bytes);
}

static void probe_cobalt(IOUSBDeviceInterface320 **device) {
    // Read-only SYS requests from DTH10-series-driver's protocol.rs.
    UInt8 bytes[4096];
    UInt8 original;
    if ((*device)->GetConfiguration(device, &original) != kIOReturnSuccess) return;
    IOReturn status = (*device)->USBDeviceOpen(device);
    printf("Open USB device: 0x%08x\n", status);
    if (status != kIOReturnSuccess) return;
    status = original == 0 ? (*device)->SetConfiguration(device, 1) : kIOReturnSuccess;
    printf("Activate configuration 1: 0x%08x\n", status);
    if (status == kIOReturnSuccess) {
        UInt8 type = 0xc1;
        unsigned length = read_request(device, "Cobalt firmware (interface)", type, 1, 0, 0, 16, bytes);
        if (length < 12) {
            type = 0xc0;
            length = read_request(device, "Cobalt firmware (device)", type, 1, 0, 0, 16, bytes);
        }
        if (length >= 12) {
            printf("Decoded firmware: %u.%u.%u\n", bytes[11], bytes[10], bytes[8] | bytes[9] << 8);
            read_request(device, "Cobalt device information", type, 1, 0, 0xc0de, sizeof(bytes), bytes);
            read_request(device, "Cobalt GPIO/status", type, 1, 0, 0x1010, 16, bytes);
            // The unit reports zero for the demod address; the PN2031 driver defaults to 0x10.
            length = read_request(device, "PN2031 synchronization register", type, 1, 0x2d10, 0x0a, 1, bytes);
            if (length == 1 && bytes[0] != 0xff)
                printf("PN2031 synchronization state: %u\n", bytes[0] & 0xf);
        }
        if (original == 0) {
            status = (*device)->SetConfiguration(device, 0);
            printf("Restore configuration 0: 0x%08x\n", status);
        }
    }
    (*device)->USBDeviceClose(device);
}

static void inspect_control_pipe(IOUSBDeviceInterface320 **device) {
    UInt8 bytes[255];
    read_control(device, "GET_CONFIGURATION", 0x08, 0, 0, 1, bytes);
    read_control(device, "GET_STATUS", 0x00, 0, 0, 2, bytes);
    read_control(device, "Device qualifier", 0x06, 0x0600, 0, 10, bytes);
    read_control(device, "Other-speed configuration", 0x06, 0x0700, 0, 64, bytes);
    unsigned length = read_control(device, "String languages", 0x06, 0x0300, 0, 255, bytes);
    if (length >= 4 && bytes[1] == 3) {
        UInt16 language = bytes[2] | (UInt16)bytes[3] << 8;
        read_control(device, "Interface string 4", 0x06, 0x0304, language, 255, bytes);
    }
    read_control(device, "Microsoft OS string probe", 0x06, 0x03ee, 0, 18, bytes);
}

static void read_idle_bulk(IOUSBDeviceInterface320 **device) {
    IOUSBFindInterfaceRequest match = {
        kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare,
        kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare
    };
    io_iterator_t interfaces = IO_OBJECT_NULL;
    IOReturn status = (*device)->CreateInterfaceIterator(device, &match, &interfaces);
    if (status != kIOReturnSuccess) {
        printf("Interface enumeration: 0x%08x\n", status);
        return;
    }
    io_service_t service = IOIteratorNext(interfaces);
    IOObjectRelease(interfaces);
    if (!service) {
        puts("No USB interface published");
        return;
    }
    IOCFPlugInInterface **plugin = NULL;
    SInt32 score = 0;
    status = IOCreatePlugInInterfaceForService(
        service, kIOUSBInterfaceUserClientTypeID, kIOCFPlugInInterfaceID, &plugin, &score);
    IOObjectRelease(service);
    if (status != kIOReturnSuccess || !plugin) {
        printf("Interface plugin: 0x%08x\n", status);
        return;
    }
    IOUSBInterfaceInterface300 **interface = NULL;
    HRESULT query = (*plugin)->QueryInterface(
        plugin, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300), (LPVOID *)&interface);
    IODestroyPlugInInterface(plugin);
    if (query != S_OK || !interface) {
        printf("USB interface query: 0x%08x\n", (unsigned)query);
        return;
    }
    status = (*interface)->USBInterfaceOpen(interface);
    if (status == kIOReturnSuccess) {
        UInt8 pipes = 0;
        (*interface)->GetNumEndpoints(interface, &pipes);
        for (UInt8 pipe = 1; pipe <= pipes; pipe++) {
            UInt8 direction, number, type, interval;
            UInt16 packet_size;
            status = (*interface)->GetPipeProperties(
                interface, pipe, &direction, &number, &type, &packet_size, &interval);
            if (status == kIOReturnSuccess && direction == 1 && number == 1 && type == 2) {
                UInt8 bytes[4096];
                UInt32 length = sizeof(bytes);
                status = (*interface)->ReadPipeTO(interface, pipe, bytes, &length, 1000, 1500);
                printf("Idle bulk IN 0x81: status 0x%08x, %u bytes\n", status, length);
                if (status == kIOReturnSuccess) {
                    for (UInt32 i = 0; i < length && i < 32; i++) printf("%02x ", bytes[i]);
                    putchar('\n');
                }
            }
        }
        (*interface)->USBInterfaceClose(interface);
    } else {
        printf("Opening USB interface: 0x%08x\n", status);
    }
    (*interface)->Release(interface);
}

static void probe_idle_bulk(IOUSBDeviceInterface320 **device) {
    UInt8 original;
    if ((*device)->GetConfiguration(device, &original) != kIOReturnSuccess) return;
    IOReturn status = (*device)->USBDeviceOpen(device);
    if (status != kIOReturnSuccess) {
        printf("Opening USB device: 0x%08x\n", status);
        return;
    }
    status = original == 0 ? (*device)->SetConfiguration(device, 1) : kIOReturnSuccess;
    printf("Activate configuration 1: 0x%08x\n", status);
    if (status == kIOReturnSuccess) {
        read_idle_bulk(device);
        if (original == 0) {
            status = (*device)->SetConfiguration(device, 0);
            printf("Restore configuration 0: 0x%08x\n", status);
        }
    }
    (*device)->USBDeviceClose(device);
}

int main(int argc, char **argv) {
    io_iterator_t devices = IO_OBJECT_NULL;
    kern_return_t status = IOServiceGetMatchingServices(
        kIOMainPortDefault, IOServiceMatching("IOUSBHostDevice"), &devices);
    if (status != KERN_SUCCESS) {
        fprintf(stderr, "USB enumeration failed: 0x%08x\n", status);
        return 1;
    }

    io_service_t service;
    int result = 1;
    while ((service = IOIteratorNext(devices))) {
        CFTypeRef vendor = IORegistryEntryCreateCFProperty(
            service, CFSTR("idVendor"), kCFAllocatorDefault, 0);
        CFTypeRef product = IORegistryEntryCreateCFProperty(
            service, CFSTR("idProduct"), kCFAllocatorDefault, 0);
        int vid = 0, pid = 0;
        if (vendor && CFGetTypeID(vendor) == CFNumberGetTypeID())
            CFNumberGetValue(vendor, kCFNumberIntType, &vid);
        if (product && CFGetTypeID(product) == CFNumberGetTypeID())
            CFNumberGetValue(product, kCFNumberIntType, &pid);
        if (vendor) CFRelease(vendor);
        if (product) CFRelease(product);
        if (vid != 0x0411 || pid != 0x017c) {
            IOObjectRelease(service);
            continue;
        }

        IOCFPlugInInterface **plugin = NULL;
        SInt32 score = 0;
        status = IOCreatePlugInInterfaceForService(
            service, kIOUSBDeviceUserClientTypeID, kIOCFPlugInInterfaceID,
            &plugin, &score);
        IOObjectRelease(service);
        if (status != KERN_SUCCESS || !plugin) {
            fprintf(stderr, "USB plugin failed: 0x%08x\n", status);
            break;
        }
        IOUSBDeviceInterface320 **device = NULL;
        HRESULT query = (*plugin)->QueryInterface(
            plugin, CFUUIDGetUUIDBytes(kIOUSBDeviceInterfaceID320),
            (LPVOID *)&device);
        IODestroyPlugInInterface(plugin);
        if (query != S_OK || !device) {
            fprintf(stderr, "USB interface query failed: 0x%08x\n", (unsigned)query);
            break;
        }

        IOUSBConfigurationDescriptorPtr config = NULL;
        status = (*device)->GetConfigurationDescriptorPtr(device, 0, &config);
        if (status == KERN_SUCCESS && config) {
            const UInt8 *bytes = (const UInt8 *)config;
            size_t length = bytes[2] | (size_t)bytes[3] << 8;
            printf("0411:017c configuration (%zu bytes)\n", length);
            for (size_t i = 0; i < length; i++)
                printf("%02x%s", bytes[i], (i + 1) % 16 == 0 || i + 1 == length ? "\n" : " ");
            inspect_control_pipe(device);
            if (argc == 2 && strcmp(argv[1], "--idle-bulk") == 0) probe_idle_bulk(device);
            if (argc == 2 && strcmp(argv[1], "--cobalt") == 0) probe_cobalt(device);
            result = 0;
        } else {
            fprintf(stderr, "Configuration descriptor unavailable: 0x%08x\n", status);
        }
        (*device)->Release(device);
        break;
    }
    IOObjectRelease(devices);
    return result;
}

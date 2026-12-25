import ctypes
import time
import uuid
from ctypes import wintypes
from datetime import datetime


ole32 = ctypes.windll.ole32

HRESULT = ctypes.c_long
DWORD = wintypes.DWORD
FLOAT = ctypes.c_float
ULONG = ctypes.c_ulong

CLSCTX_ALL = 23
DEVICE_STATE_ACTIVE = 1
STGM_READ = 0


class GUID(ctypes.Structure):

    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, value=None):

        super().__init__()

        if value:
            raw = uuid.UUID(value).bytes_le
            ctypes.memmove(ctypes.byref(self), raw, 16)


ole32.CoInitializeEx.argtypes = [
    ctypes.c_void_p,
    DWORD
]
ole32.CoInitializeEx.restype = HRESULT

ole32.CoCreateInstance.argtypes = [
    ctypes.POINTER(GUID),
    ctypes.c_void_p,
    DWORD,
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p)
]
ole32.CoCreateInstance.restype = HRESULT

ole32.CoUninitialize.argtypes = []
ole32.CoUninitialize.restype = None

ole32.PropVariantClear.argtypes = [
    ctypes.c_void_p
]
ole32.PropVariantClear.restype = HRESULT


CLSID_MMDEVICE_ENUMERATOR = GUID(
    "BCDE0395-E52F-467C-8E3D-C4579291692E"
)

IID_IMMDEVICE_ENUMERATOR = GUID(
    "A95664D2-9614-4F35-A746-DE8DB63617E6"
)

IID_IAUDIO_ENDPOINT_VOLUME = GUID(
    "5CDF2C82-841E-4546-9722-0CF74078229A"
)

PKEY_DEVICE_FRIENDLY_NAME = GUID(
    "A45C254E-DF1C-4EFD-8020-67D146A850E0"
)


class PROPVARIANT_UNION(ctypes.Union):

    _fields_ = [
        ("pwszVal", ctypes.c_void_p),
        ("data", ctypes.c_byte * 16),
    ]


class PROPVARIANT(ctypes.Structure):

    _anonymous_ = ("u",)

    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("wReserved1", ctypes.c_ushort),
        ("wReserved2", ctypes.c_ushort),
        ("wReserved3", ctypes.c_ushort),
        ("u", PROPVARIANT_UNION),
    ]


class PROPERTYKEY(ctypes.Structure):

    _fields_ = [
        ("fmtid", GUID),
        ("pid", DWORD),
    ]


def check_hr(hr):

    if hr < 0:

        raise OSError(
            f"Windows API error: 0x{hr & 0xFFFFFFFF:08X}"
        )


def method(ptr, index, restype, *argtypes):

    if not ptr:
        raise ValueError("Invalid COM interface pointer.")

    vtable = ctypes.cast(
        ptr,
        ctypes.POINTER(
            ctypes.POINTER(ctypes.c_void_p)
        )
    ).contents

    return ctypes.WINFUNCTYPE(
        restype,
        ctypes.c_void_p,
        *argtypes
    )(vtable[index])


def release(ptr):

    if ptr and ptr.value:

        method(
            ptr,
            2,
            ULONG
        )(ptr)

        ptr.value = None


class MicLocker:

    def __init__(self):

        self.enumerator = ctypes.c_void_p()
        self.initialized = False
        self.devices = []

        hr = ole32.CoInitializeEx(None, 0)
        check_hr(hr)

        self.initialized = True

        try:

            check_hr(
                ole32.CoCreateInstance(
                    ctypes.byref(CLSID_MMDEVICE_ENUMERATOR),
                    None,
                    CLSCTX_ALL,
                    ctypes.byref(IID_IMMDEVICE_ENUMERATOR),
                    ctypes.byref(self.enumerator)
                )
            )

        except Exception:

            self.close()
            raise

    def enumerate_microphones(self):

        collection = ctypes.c_void_p()

        try:

            check_hr(
                method(
                    self.enumerator,
                    3,
                    HRESULT,
                    DWORD,
                    DWORD,
                    ctypes.POINTER(ctypes.c_void_p)
                )(
                    self.enumerator,
                    1,
                    DEVICE_STATE_ACTIVE,
                    ctypes.byref(collection)
                )
            )

            count = DWORD()

            check_hr(
                method(
                    collection,
                    3,
                    HRESULT,
                    ctypes.POINTER(DWORD)
                )(
                    collection,
                    ctypes.byref(count)
                )
            )

            devices = []

            for i in range(count.value):

                device = ctypes.c_void_p()

                try:

                    check_hr(
                        method(
                            collection,
                            4,
                            HRESULT,
                            DWORD,
                            ctypes.POINTER(ctypes.c_void_p)
                        )(
                            collection,
                            i,
                            ctypes.byref(device)
                        )
                    )

                    name = self.get_device_name(device)

                    devices.append({
                        "name": name,
                        "device": device
                    })

                    self.devices.append(device)

                except Exception:

                    release(device)
                    raise

            return devices

        finally:

            release(collection)

    def get_device_name(self, device):

        store = ctypes.c_void_p()

        try:

            check_hr(
                method(
                    device,
                    4,
                    HRESULT,
                    DWORD,
                    ctypes.POINTER(ctypes.c_void_p)
                )(
                    device,
                    STGM_READ,
                    ctypes.byref(store)
                )
            )

            key = PROPERTYKEY()
            key.fmtid = PKEY_DEVICE_FRIENDLY_NAME
            key.pid = 14

            value = PROPVARIANT()

            try:

                check_hr(
                    method(
                        store,
                        5,
                        HRESULT,
                        ctypes.POINTER(PROPERTYKEY),
                        ctypes.POINTER(PROPVARIANT)
                    )(
                        store,
                        ctypes.byref(key),
                        ctypes.byref(value)
                    )
                )

                if value.vt == 31 and value.pwszVal:
                    return ctypes.wstring_at(value.pwszVal)

                return "Unknown microphone"

            finally:

                ole32.PropVariantClear(
                    ctypes.byref(value)
                )

        finally:

            release(store)

    def get_endpoint_volume(self, device):

        endpoint = ctypes.c_void_p()

        try:

            check_hr(
                method(
                    device,
                    3,
                    HRESULT,
                    ctypes.POINTER(GUID),
                    DWORD,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p)
                )(
                    device,
                    ctypes.byref(IID_IAUDIO_ENDPOINT_VOLUME),
                    CLSCTX_ALL,
                    None,
                    ctypes.byref(endpoint)
                )
            )

            return endpoint

        except Exception:

            release(endpoint)
            raise

    def get_volume(self, endpoint):

        volume = FLOAT()

        check_hr(
            method(
                endpoint,
                9,
                HRESULT,
                ctypes.POINTER(FLOAT)
            )(
                endpoint,
                ctypes.byref(volume)
            )
        )

        return round(volume.value * 100, 2)

    def set_volume(self, endpoint, value):

        if not 0 <= value <= 100:
            raise ValueError("Volume must be between 0 and 100.")

        scalar = FLOAT(value / 100.0)

        context = GUID(
            "00000000-0000-0000-0000-000000000000"
        )

        check_hr(
            method(
                endpoint,
                7,
                HRESULT,
                FLOAT,
                ctypes.POINTER(GUID)
            )(
                endpoint,
                scalar,
                ctypes.byref(context)
            )
        )

    def close(self):

        for device in self.devices:
            release(device)

        self.devices.clear()

        release(self.enumerator)

        if self.initialized:
            ole32.CoUninitialize()
            self.initialized = False


def log(message, level="INFO"):

    timestamp = datetime.now().strftime("%H:%M:%S")

    print(
        f"[{timestamp}] [{level}] {message}",
        flush=True
    )


def main():

    print()
    print("=" * 55)
    print("             MICROPHONE GAIN LOCKER BY COZY ❤️")
    print("=" * 55)
    print()

    locker = None
    endpoint = None

    try:

        locker = MicLocker()

        log("Searching for microphones...")

        microphones = locker.enumerate_microphones()

        if not microphones:

            log(
                "No active microphone devices found.",
                "ERROR"
            )

            return

        print()
        print("Available microphones:")
        print("-" * 55)

        for i, mic in enumerate(microphones):
            print(f" [{i + 1}] {mic['name']}")

        print("-" * 55)

        while True:

            try:

                choice = int(
                    input("\nSelect microphone: ")
                )

                if 1 <= choice <= len(microphones):
                    break

                print("Invalid selection.")

            except ValueError:
                print("Enter a valid number.")

        selected = microphones[choice - 1]

        endpoint = locker.get_endpoint_volume(
            selected["device"]
        )

        print()
        log(f"Selected: {selected['name']}")

        while True:

            try:

                target = float(
                    input("Target microphone volume (0-100): ")
                )

                if 0 <= target <= 100:
                    break

                print("Volume must be between 0 and 100.")

            except ValueError:
                print("Enter a valid number.")

        print()
        print("=" * 55)

        log("MICROPHONE LOCK ACTIVE")
        log(f"Target volume: {target}%")
        log("Press CTRL+C to stop.")

        print("=" * 55)
        print()

        CHECK_INTERVAL = 0.25
        TOLERANCE = 0.1

        while True:

            try:

                current = locker.get_volume(endpoint)

                difference = abs(current - target)

                if difference > TOLERANCE:

                    locker.set_volume(endpoint, target)

                    log(
                        f"Volume corrected: "
                        f"{current:.1f}% -> "
                        f"{target:.1f}%",
                        "ADJUST"
                    )

                time.sleep(CHECK_INTERVAL)

            except OSError as error:

                log(
                    f"Audio API error: {error}",
                    "ERROR"
                )

                time.sleep(1)

    except KeyboardInterrupt:

        print()
        log("Microphone locker stopped.", "STOP")

    except Exception as error:

        log(
            f"Fatal error: {error}",
            "ERROR"
        )

    finally:

        if endpoint:
            release(endpoint)

        if locker:
            locker.close()


if __name__ == "__main__":
    main()

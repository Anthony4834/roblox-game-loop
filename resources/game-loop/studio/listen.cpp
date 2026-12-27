// x64 Native Tools: cl /std:c++17 /EHsc /W4 /O2 listen.cpp /link ole32.lib mmdevapi.lib avrt.lib
// Source pattern: collect-the-fallen-stars/work/whale-lab/listen.cpp
// https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/
#define NOMINMAX
#include <windows.h>
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <avrt.h>
#include <mmdeviceapi.h>
#include <wrl.h>
#include <algorithm>
#include <cstdio>
#include <cwchar>
#include <cstdint>
#include <string>

using namespace Microsoft::WRL;

struct Handle {
    HANDLE value;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
    explicit Handle(HANDLE h) : value(h) {}
    Handle(const Handle&) = delete;
};

class Activation final : public RuntimeClass<RuntimeClassFlags<ClassicCom>,
                                             IActivateAudioInterfaceCompletionHandler, FtmBase> {
public:
    Handle done{CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    ComPtr<IAudioClient> audio;
    STDMETHOD(ActivateCompleted)(IActivateAudioInterfaceAsyncOperation* op) override {
        ComPtr<IUnknown> result;
        HRESULT code = E_FAIL;
        if (SUCCEEDED(op->GetActivateResult(&code, &result)) && SUCCEEDED(code) && result)
            result.As(&audio);
        SetEvent(done.value);
        return S_OK;
    }
};

static uint64_t number(const wchar_t* s) {
    if (*s < L'1' || *s > L'9') return 0;
    uint64_t v = 0;
    for (; *s; ++s) {
        if (*s < L'0' || *s > L'9') return 0;
        unsigned digit = *s - L'0';
        if (v > (UINT64_MAX - digit) / 10) return 0;
        v = v * 10 + digit;
    }
    return v;
}

static bool valid(HANDLE p, uint64_t start) {
    FILETIME created, exited, kernel, user;
    wchar_t path[32768]{};
    DWORD size = _countof(path);
    if (!GetProcessTimes(p, &created, &exited, &kernel, &user) ||
        !QueryFullProcessImageNameW(p, 0, path, &size)) return false;
    const auto name = wcsrchr(path, L'\\');
    return name && !_wcsicmp(name + 1, L"RobloxStudioBeta.exe") &&
        ((uint64_t(created.dwHighDateTime) << 32) | created.dwLowDateTime) == start &&
        WaitForSingleObject(p, 0) == WAIT_TIMEOUT;
}

struct Wave {
    char riff[4]{'R','I','F','F'};
    DWORD length = 36;
    char format[8]{'W','A','V','E','f','m','t',' '};
    DWORD fmtBytes = 16;
    WORD pcm = 1, channels = 2;
    DWORD rate = 48000, bytesPerSecond = 192000;
    WORD frame = 4, bits = 16;
    char data[4]{'d','a','t','a'};
    DWORD bytes = 0;
};
static_assert(sizeof(Wave) == 44);

static bool writeAll(HANDLE f, const void* data, DWORD n) {
    DWORD sent;
    return WriteFile(f, data, n, &sent, nullptr) && sent == n;
}

// Windows schedules registered capture threads ahead of ordinary work, so a busy PC cannot starve the stream.
struct Priority {
    DWORD task = 0;
    HANDLE value = AvSetMmThreadCharacteristicsW(L"Pro Audio", &task);
    ~Priority() { if (value) AvRevertMmThreadCharacteristics(value); }
};

// No blocking stdin reads. EOF and STOP close a valid stream. ABORT never seals it.
static int command(HANDLE input, std::string& pending) {
    DWORD n;
    if (!PeekNamedPipe(input, nullptr, 0, nullptr, &n, nullptr))
        return GetLastError() == ERROR_BROKEN_PIPE && pending.empty() ? 1 : -1;
    if (!n) return 0;
    char buf[8];
    if (n > sizeof(buf) || !ReadFile(input, buf, n, &n, nullptr)) return -1;
    pending.append(buf, n);
    if (pending == "STOP\n" || pending == "STOP\r\n") return 1;
    return pending.size() >= 6 || pending.find('\n') != std::string::npos ? -1 : 0;
}

static bool record(HANDLE process, DWORD pid, HANDLE output, HANDLE input, DWORD limit, bool& gap) {
    auto callback = Make<Activation>();
    if (!callback || !callback->done.value) return false;
    AUDIOCLIENT_ACTIVATION_PARAMS params{};
    params.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
    params.ProcessLoopbackParams.TargetProcessId = pid;
    params.ProcessLoopbackParams.ProcessLoopbackMode = PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE;
    PROPVARIANT options{};
    options.vt = VT_BLOB;
    options.blob.cbSize = sizeof(params);
    options.blob.pBlobData = reinterpret_cast<BYTE*>(&params);
    ComPtr<IActivateAudioInterfaceAsyncOperation> op;
    if (FAILED(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, __uuidof(IAudioClient),
                                          &options, callback.Get(), &op))) return false;
    std::string pending;
    const auto deadline = GetTickCount64() + limit;
    const auto activateBy = std::min(deadline, GetTickCount64() + 4000);
    while (WaitForSingleObject(callback->done.value, 5) != WAIT_OBJECT_0) {
        if (command(input, pending) || GetTickCount64() >= activateBy ||
            WaitForSingleObject(process, 0) != WAIT_TIMEOUT) return false;
    }
    auto audio = callback->audio;
    WAVEFORMATEX format{WAVE_FORMAT_PCM, 2, 48000, 192000, 4, 16, 0};
    ComPtr<IAudioCaptureClient> stream;
    Wave wave;
    if (!audio || command(input, pending) ||
        FAILED(audio->Initialize(AUDCLNT_SHAREMODE_SHARED,
               AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
               2000000, 0, &format, nullptr)) ||
        FAILED(audio->GetService(IID_PPV_ARGS(&stream))) ||
        !writeAll(output, &wave, sizeof(wave)) || FAILED(audio->Start())) return false;

    Priority priority;
    BYTE silence[4096]{};
    uint64_t first = 0;
    while (GetTickCount64() < deadline) {
        if (WaitForSingleObject(process, 0) != WAIT_TIMEOUT) return false;
        int state = command(input, pending);
        if (state < 0) return false;
        if (state == 1) break;
        UINT32 n = 0;
        if (FAILED(stream->GetNextPacketSize(&n))) return false;
        if (!n) { Sleep(3); continue; }
        DWORD flags = 0;
        BYTE* data = nullptr;
        UINT64 qpc = 0;
        if (stream->GetBuffer(&data, &n, &flags, nullptr, &qpc) != S_OK) return false;
        bool ok = n > 0 && n <= 48000 && qpc &&
                  !(flags & AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR) &&
                  !(wave.bytes && (flags & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY));
        if (!first && ok) {
            first = qpc;
            // WASAPI supplies QPC converted to 100 ns. Python uses perf_counter_ns.
            if (printf("%llu\n", first) < 0 || fflush(stdout)) ok = false;
        }
        if (ok) {
            const uint64_t expected = first + uint64_t(wave.bytes / 4) * 10000000 / 48000;
            if (qpc > expected + 200000 || qpc + 200000 < expected) ok = false;
        }
        if (!ok) {
            gap = true;
            fprintf(stderr, "flags %lu frames %u wrote %lu qpc %llu first %llu\n", flags, n, wave.bytes / 4, qpc, first);
        }
        if (ok && flags & AUDCLNT_BUFFERFLAGS_SILENT) {
            for (DWORD i = 0; ok && i < n; i += 1024)
                ok = writeAll(output, silence, std::min<DWORD>(1024, n - i) * 4);
        } else if (ok) {
            ok = data && writeAll(output, data, n * 4);
        }
        if (FAILED(stream->ReleaseBuffer(n)) || !ok) return false;
        wave.bytes += n * 4;
    }
    if (FAILED(audio->Stop()) || !wave.bytes || !pending.empty() && pending.back() != '\n' ||
        WaitForSingleObject(process, 0) != WAIT_TIMEOUT) return false;
    wave.length += wave.bytes;
    return SetFilePointer(output, 0, nullptr, FILE_BEGIN) == 0 &&
           writeAll(output, &wave, sizeof(wave)) && FlushFileBuffers(output);
}

int wmain(int argc, wchar_t** argv) {
    if (argc != 9 || wcscmp(argv[1], L"--pid") || wcscmp(argv[3], L"--start") ||
        wcscmp(argv[5], L"--out") || wcscmp(argv[7], L"--max-ms")) return 2;
    const auto pid = number(argv[2]), start = number(argv[4]), limit = number(argv[8]);
    HANDLE input = GetStdHandle(STD_INPUT_HANDLE);
    DWORD session;
    if (!pid || pid > MAXDWORD || !start || !limit || limit > 1800000 ||
        GetFileType(input) != FILE_TYPE_PIPE || !ProcessIdToSessionId(DWORD(pid), &session) ||
        session != WTSGetActiveConsoleSessionId()) return 2;
    Handle process(OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, FALSE, DWORD(pid)));
    if (!process.value || !valid(process.value, start)) return 2;
    if (FAILED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))) return 1;
    Handle file(CreateFileW(argv[6], GENERIC_WRITE | DELETE, FILE_SHARE_READ, nullptr, CREATE_NEW,
                            FILE_ATTRIBUTE_NORMAL, nullptr));
    if (file.value == INVALID_HANDLE_VALUE) return 2;
    bool gap = false;
    bool ok = record(process.value, DWORD(pid), file.value, input, DWORD(limit), gap);
    if (!ok) {
        FILE_DISPOSITION_INFO discard{TRUE};
        SetFileInformationByHandle(file.value, FileDispositionInfo, &discard, sizeof(discard));
    }
    CoUninitialize();
    return ok ? 0 : gap ? 3 : 1;
}

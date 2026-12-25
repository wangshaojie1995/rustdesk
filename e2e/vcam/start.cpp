// Registers the virtual camera and keeps it alive until <stop file> exists.
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfvirtualcamera.h>
#include <cstdio>
#pragma comment(lib, "mfplat.lib")
#pragma comment(lib, "mfsensorgroup.lib")
#pragma comment(lib, "ole32.lib")

int wmain(int argc, wchar_t** argv) {
  if (argc < 3) return 2;
  bool all = wcscmp(argv[2], L"all") == 0;
  HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
  hr = MFStartup(MF_VERSION);
  wprintf(L"MFStartup %08lx\n", hr);
  IMFVirtualCamera* cam = nullptr;
  hr = MFCreateVirtualCamera(MFVirtualCameraType_SoftwareCameraSource, MFVirtualCameraLifetime_Session,
                             all ? MFVirtualCameraAccess_AllUsers : MFVirtualCameraAccess_CurrentUser,
                             L"E2E Camera", L"{3CAD447D-F283-4AF4-A3B2-6F5363309F52}", nullptr, 0, &cam);
  wprintf(L"MFCreateVirtualCamera(%ls) %08lx\n", argv[2], hr);
  if (FAILED(hr)) return 1;
  hr = cam->Start(nullptr);
  wprintf(L"Start %08lx\n", hr);
  fflush(stdout);
  if (FAILED(hr)) return 1;
  while (GetFileAttributesW(argv[1]) == INVALID_FILE_ATTRIBUTES) Sleep(200);
  cam->Remove();
  return 0;
}

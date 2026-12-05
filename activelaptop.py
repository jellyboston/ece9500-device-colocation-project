import socket
import time

# Default gateway IP (usually 192.168.43.1 on Android or 172.20.10.1 on iPhone)
# Leave as "auto" to detect your hotspot's gateway IP automatically, or hardcode it.
TARGET_IP = "10.101.25.189"
TARGET_PORT = 9999
RATE_HZ = 2  # Packets per second (matches 20ms interval)

def get_gateway_ip():
    # Connects a dummy UDP socket to find the active local Wi-Fi interface IP
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        # Replace last octet with .1 (works for almost all mobile hotspots)
        return ".".join(local_ip.split(".")[:-1]) + ".1"
    finally:
        s.close()

if TARGET_IP == "auto":
    TARGET_IP = get_gateway_ip()

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
payload = b"CSI_PING" * 4  # 32-byte payload (keeps airtime short)
interval = 1.0 / RATE_HZ

print(f"Transmitting Wi-Fi frames to {TARGET_IP}:{TARGET_PORT} at {RATE_HZ} Hz...")
print("Press Ctrl+C to stop.")

count = 0
start_time = time.perf_counter()

try:
    while True:
        next_tick = start_time + (count * interval)
        sock.sendto(payload, (TARGET_IP, TARGET_PORT))
        count += 1
        
        if count % (RATE_HZ * 2) == 0:
            print(f"Sent {count} packets...")
            
        sleep_time = next_tick - time.perf_counter()
        if sleep_time > 0:
            time.sleep(sleep_time)
except KeyboardInterrupt:
    print(f"\nStopped after {count} packets.")
import socket

SUPPORTED_QUERIES = (
    "What is the average moisture inside our kitchen fridges in the past hours, week and month?",
    "What is the average water consumption per cycle across our smart dishwashers in the past hour, week and month?",
    "Which house consumed more electricity in the past 24 hours, and by how much?",
)


def main():
    server_ip = input("Enter server IP address: ").strip()
    server_port = int(input("Enter server port: "))

    print("\nSupported queries:")
    for query in SUPPORTED_QUERIES:
        print("- " + query)

    # Normalize capitalization, but send the official question text to the server.
    lookup = {query.casefold(): query for query in SUPPORTED_QUERIES}

    try:
        with socket.create_connection((server_ip, server_port), timeout=30) as client:
            client.settimeout(60)
            with client.makefile("r", encoding="utf-8", newline="\n") as replies:
                while True:
                    user_input = input("\nEnter a supported query (or 'exit' to quit): ").strip()

                    if user_input.casefold() == "exit":
                        break

                    query = lookup.get(user_input.casefold())
                    if query is None:
                        print("Sorry, this query cannot be processed. Please try one of the supported queries.")
                        continue

                    client.sendall((query + "\n").encode("utf-8"))
                    response = replies.readline()
                    if not response:
                        print("Server disconnected.")
                        break
                    print("Server response:", response.rstrip("\r\n"))
    except (OSError, ValueError) as error:
        print("Connection error:", error)


if __name__ == "__main__":
    main()

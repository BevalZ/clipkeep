package com.clipkeep.android;

import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.Arrays;
import java.util.Base64;

import static java.nio.charset.StandardCharsets.UTF_8;

/** Only runs on loopback. LanProtocol and Transfer are compiled from the v0.15.0 tag. */
public class LegacyPeer {
    private static final int IMAGE = 0x434b4931, PAIR = 0x434b5031;
    private static final int CAPABILITY_REPLY = 0x434b5232, RECEIPT = 0x434b4132;

    private static void require(boolean value) {
        if (!value) throw new AssertionError();
    }

    private static Socket accept(ServerSocket server) throws IOException {
        Socket socket = server.accept();
        socket.setSoTimeout(8000);
        require(socket.getInetAddress().isLoopbackAddress());
        return socket;
    }

    private static void receive(ServerSocket server, byte[] key, byte[] expected,
                                boolean image, boolean supportsChunks) throws Exception {
        boolean large = expected.length > LanProtocol.CHUNK_BYTES;
        if (large) {
            // A pre-chunk receiver closes the probe without replying.
            try (Socket probe = accept(server)) {
                LanProtocol.Message request = LanProtocol.readMessage(probe.getInputStream(), key);
                require(request.capabilityProbe());
                if (supportsChunks) {
                    byte[] reply = Arrays.copyOf(request.bytes, 33);
                    reply[32] = 1;
                    LanProtocol.writePayload(probe.getOutputStream(), key, CAPABILITY_REPLY, reply);
                }
            }
        }
        try (Socket socket = accept(server)) {
            InputStream in = socket.getInputStream();
            OutputStream out = socket.getOutputStream();
            LanProtocol.Message first = LanProtocol.readMessage(in, key);
            LanProtocol.Message message = LanProtocol.assemble(in, key, first);
            require(message.image() == image && Arrays.equals(message.bytes, expected));
            require(first.chunk() == (large && supportsChunks));
            if (first.chunk()) LanProtocol.writePayload(out, key, RECEIPT, first.chunk.id);
            else LanProtocol.writeAck(out, key);
        }
    }

    public static void main(String[] args) throws Exception {
        Path root = Paths.get(args[0]);
        byte[] intoRust = Files.readAllBytes(root.resolve("into-rust"));
        byte[] intoJava = LanProtocol.newKey();
        Base64.Encoder encoder = Base64.getUrlEncoder().withoutPadding();
        LanProtocol.Peer peer = LanProtocol.parseCode("cklan1://127.0.0.3:45788/" + encoder.encodeToString(intoRust));
        byte[] png = Files.readAllBytes(root.resolve("small.png"));
        byte[] large = Files.readAllBytes(root.resolve("large.png"));
        require(large.length > 2 * LanProtocol.CHUNK_BYTES);
        String small = "拾贴 🪟 Windows ↔ Android 0.15.0";
        String edge = "t".repeat(LanProtocol.CHUNK_BYTES);
        String fallback = "f".repeat(LanProtocol.CHUNK_BYTES + 1);
        String big = "a".repeat(LanProtocol.MAX_TEXT_BYTES);
        try (ServerSocket server = new ServerSocket()) {
            server.setReuseAddress(true);
            server.bind(new InetSocketAddress("127.0.0.4", LanProtocol.PORT));
            server.setSoTimeout(15000);
            Files.write(root.resolve("into-java"), intoJava);
            Transfer.probe(peer);
            for (String text : new String[]{small, edge, fallback}) {
                Transfer.send(peer, out -> LanProtocol.writeText(out, intoRust, text));
            }
            Transfer.send(peer, out -> LanProtocol.writePayload(out, intoRust, IMAGE, png));
            String pair = "{\"name\":\"legacy\",\"key\":\"" + encoder.encodeToString(intoJava) + "\"}";
            Transfer.send(peer, out -> LanProtocol.writePayload(out, intoRust, PAIR, pair.getBytes(UTF_8)));
            require(Transfer.supportsChunked(peer));
            Transfer.sendChunked(peer, "CKL1".getBytes(UTF_8), big.getBytes(UTF_8));
            require(Transfer.supportsChunked(peer));
            Transfer.sendChunked(peer, "CKI1".getBytes(UTF_8), large);
            System.out.println("PASS Java v0.15.0 to Rust, including return pairing and both receipts");

            receive(server, intoJava, small.getBytes(UTF_8), false, true);
            receive(server, intoJava, edge.getBytes(UTF_8), false, true);
            receive(server, intoJava, fallback.getBytes(UTF_8), false, false);
            receive(server, intoJava, big.getBytes(UTF_8), false, true);
            receive(server, intoJava, png, true, true);
            receive(server, intoJava, large, true, true);
            System.out.println("PASS Rust to Java v0.15.0, including fallback and both receipts");
        }
    }
}

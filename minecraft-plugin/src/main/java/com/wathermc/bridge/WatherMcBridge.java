package com.wathermc.bridge;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import org.bukkit.Bukkit;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.PlayerDeathEvent;
import org.bukkit.event.player.AsyncPlayerChatEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.plugin.java.JavaPlugin;

public final class WatherMcBridge extends JavaPlugin implements Listener {
    private final ExecutorService sender = Executors.newSingleThreadExecutor(r -> {
        Thread thread = new Thread(r, "WatherMc-Webhook");
        thread.setDaemon(true);
        return thread;
    });

    @Override
    public void onEnable() {
        saveDefaultConfig();
        Bukkit.getPluginManager().registerEvents(this, this);
        if (getConfig().getBoolean("events.server-start-stop", true))
            post("Servidor iniciado", serverName() + " está disponible.");
        getLogger().info("WatherMcBridge activado.");
    }

    @Override
    public void onDisable() {
        if (getConfig().getBoolean("events.server-start-stop", true))
            post("Servidor detenido", serverName() + " se está apagando.");
        sender.shutdown();
    }

    @EventHandler
    public void onJoin(PlayerJoinEvent event) {
        if (getConfig().getBoolean("events.player-join", true))
            post("Jugador conectado", event.getPlayer().getName() + " ha entrado al servidor.");
    }

    @EventHandler
    public void onQuit(PlayerQuitEvent event) {
        if (getConfig().getBoolean("events.player-quit", true))
            post("Jugador desconectado", event.getPlayer().getName() + " ha salido del servidor.");
    }

    @EventHandler
    public void onChat(AsyncPlayerChatEvent event) {
        if (getConfig().getBoolean("events.player-chat", true))
            post("Chat Minecraft", event.getPlayer().getName() + ": " + event.getMessage());
    }

    @EventHandler
    public void onDeath(PlayerDeathEvent event) {
        if (getConfig().getBoolean("events.player-death", true))
            post("Muerte de jugador", event.getDeathMessage() == null
                    ? event.getEntity().getName() + " ha muerto."
                    : event.getDeathMessage());
    }

    private String serverName() {
        return getConfig().getString("server-name", "Minecraft");
    }

    private void post(String title, String message) {
        String webhook = getConfig().getString("webhook-url", "").trim();
        if (!webhook.startsWith("https://discord.com/api/webhooks/")) return;
        String content = "**[" + safe(serverName()) + "] " + safe(title) + "**\n"
                + safe(message).replace("@", "@​");
        sender.submit(() -> sendWebhook(webhook, content));
    }

    private void sendWebhook(String webhook, String content) {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(webhook).openConnection();
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setConnectTimeout(5000);
            connection.setReadTimeout(5000);
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            String payload = "{\"content\":\"" + json(content) + "\",\"allowed_mentions\":{\"parse\":[]}}";
            byte[] bytes = payload.getBytes(StandardCharsets.UTF_8);
            connection.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream output = connection.getOutputStream()) {
                output.write(bytes);
            }
            int status = connection.getResponseCode();
            if (status < 200 || status >= 300)
                getLogger().warning("Discord webhook respondió con HTTP " + status);
        } catch (Exception exception) {
            getLogger().warning("No se pudo enviar el evento a Discord: " + exception.getMessage());
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private String safe(String value) {
        return value.replace("*", "\\*").replace("_", "\\_");
    }

    private String json(String value) {
        return value.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t");
    }
}

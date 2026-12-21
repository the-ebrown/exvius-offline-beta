.class public final Lcom/exvius/local/FriendExPatch;
.super Ljava/lang/Object;
.source "FriendExPatch.java"


# static fields
.field private static final FRIEND_LIST_KEYS:[Ljava/lang/String;


# direct methods
.method static constructor <clinit>()V
    .locals 3

    .line 29
    const/4 v0, 0x7

    new-array v0, v0, [Ljava/lang/String;

    const/4 v1, 0x0

    const-string v2, "Txkgy80q"

    aput-object v2, v0, v1

    const/4 v1, 0x1

    const-string v2, "56gJBnVh"

    aput-object v2, v0, v1

    const/4 v1, 0x2

    const-string v2, "9Qt5cI0n"

    aput-object v2, v0, v1

    const/4 v1, 0x3

    const-string v2, "hZR64mDe"

    aput-object v2, v0, v1

    const/4 v1, 0x4

    const-string v2, "f6yGgCj2"

    aput-object v2, v0, v1

    const/4 v1, 0x5

    const-string v2, "Zry21RW3"

    aput-object v2, v0, v1

    const/4 v1, 0x6

    const-string v2, "RQg4Db0L"

    aput-object v2, v0, v1

    sput-object v0, Lcom/exvius/local/FriendExPatch;->FRIEND_LIST_KEYS:[Ljava/lang/String;

    return-void
.end method

.method private constructor <init>()V
    .locals 0

    .line 39
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static attachCustomRules(Landroid/content/Context;Landroid/content/res/Resources;)V
    .locals 5

    .line 95
    :try_start_0
    invoke-static {p0}, Lcom/exvius/local/DataUpdates;->dataRoot(Landroid/content/Context;)Ljava/io/File;

    move-result-object v0

    .line 96
    new-instance v1, Ljava/io/File;

    const-string v2, "client/custom-rules.apk"

    invoke-direct {v1, v0, v2}, Ljava/io/File;-><init>(Ljava/io/File;Ljava/lang/String;)V

    .line 97
    invoke-virtual {v1}, Ljava/io/File;->isFile()Z

    move-result v0

    if-nez v0, :cond_0

    .line 98
    const/4 v0, 0x0

    invoke-virtual {p0, v0}, Landroid/content/Context;->getExternalFilesDir(Ljava/lang/String;)Ljava/io/File;

    move-result-object v0

    .line 99
    if-eqz v0, :cond_0

    .line 100
    new-instance v1, Ljava/io/File;

    const-string v2, "custom-rules.apk"

    invoke-direct {v1, v0, v2}, Ljava/io/File;-><init>(Ljava/io/File;Ljava/lang/String;)V

    .line 103
    :cond_0
    invoke-virtual {v1}, Ljava/io/File;->isFile()Z

    move-result v0

    if-nez v0, :cond_1

    .line 104
    return-void

    .line 106
    :cond_1
    sget v0, Landroid/os/Build$VERSION;->SDK_INT:I

    const/16 v2, 0x1e

    const/4 v3, 0x0

    const/4 v4, 0x1

    if-lt v0, v2, :cond_4

    .line 107
    new-instance p0, Landroid/content/res/loader/ResourcesLoader;

    invoke-direct {p0}, Landroid/content/res/loader/ResourcesLoader;-><init>()V

    .line 108
    const/high16 v0, 0x10000000

    invoke-static {v1, v0}, Landroid/os/ParcelFileDescriptor;->open(Ljava/io/File;I)Landroid/os/ParcelFileDescriptor;

    move-result-object v0
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_1

    .line 110
    :try_start_1
    invoke-static {v0}, Landroid/content/res/loader/ResourcesProvider;->loadFromApk(Landroid/os/ParcelFileDescriptor;)Landroid/content/res/loader/ResourcesProvider;

    move-result-object v1

    invoke-virtual {p0, v1}, Landroid/content/res/loader/ResourcesLoader;->addProvider(Landroid/content/res/loader/ResourcesProvider;)V
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 112
    if-eqz v0, :cond_2

    .line 113
    :try_start_2
    invoke-virtual {v0}, Landroid/os/ParcelFileDescriptor;->close()V

    .line 116
    :cond_2
    new-array v0, v4, [Landroid/content/res/loader/ResourcesLoader;

    aput-object p0, v0, v3

    invoke-virtual {p1, v0}, Landroid/content/res/Resources;->addLoaders([Landroid/content/res/loader/ResourcesLoader;)V

    .line 117
    goto :goto_0

    .line 112
    :catchall_0
    move-exception p0

    if-eqz v0, :cond_3

    .line 113
    invoke-virtual {v0}, Landroid/os/ParcelFileDescriptor;->close()V

    .line 115
    :cond_3
    throw p0

    .line 118
    :cond_4
    const-class p1, Landroid/content/res/AssetManager;

    const-string v0, "addAssetPath"

    new-array v2, v4, [Ljava/lang/Class;

    const-class v4, Ljava/lang/String;

    aput-object v4, v2, v3

    invoke-virtual {p1, v0, v2}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;

    move-result-object p1

    .line 119
    invoke-virtual {p0}, Landroid/content/Context;->getAssets()Landroid/content/res/AssetManager;

    move-result-object p0

    invoke-virtual {v1}, Ljava/io/File;->getPath()Ljava/lang/String;

    move-result-object v0

    filled-new-array {v0}, [Ljava/lang/Object;

    move-result-object v0

    invoke-virtual {p1, p0, v0}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_1

    .line 122
    :goto_0
    goto :goto_1

    .line 121
    :catchall_1
    move-exception p0

    .line 123
    :goto_1
    return-void
.end method

.method public static patchResponse(Ljava/lang/String;[B)[B
    .locals 9

    .line 42
    if-eqz p1, :cond_c

    array-length p0, p1

    const/16 v0, 0x18

    if-lt p0, v0, :cond_c

    const/4 p0, 0x0

    aget-byte v0, p1, p0

    const/16 v1, 0x7b

    if-eq v0, v1, :cond_0

    goto/16 :goto_7

    .line 46
    :cond_0
    :try_start_0
    new-instance v0, Ljava/lang/String;

    sget-object v1, Ljava/nio/charset/StandardCharsets;->UTF_8:Ljava/nio/charset/Charset;

    invoke-direct {v0, p1, v1}, Ljava/lang/String;-><init>([BLjava/nio/charset/Charset;)V

    .line 47
    nop

    .line 48
    move v1, p0

    :goto_0
    sget-object v2, Lcom/exvius/local/FriendExPatch;->FRIEND_LIST_KEYS:[Ljava/lang/String;

    array-length v2, v2

    const/4 v3, 0x1

    if-ge v1, v2, :cond_2

    .line 49
    sget-object v2, Lcom/exvius/local/FriendExPatch;->FRIEND_LIST_KEYS:[Ljava/lang/String;

    aget-object v2, v2, v1

    invoke-virtual {v0, v2}, Ljava/lang/String;->indexOf(Ljava/lang/String;)I

    move-result v2

    if-ltz v2, :cond_1

    .line 50
    nop

    .line 51
    move v1, v3

    goto :goto_1

    .line 48
    :cond_1
    add-int/lit8 v1, v1, 0x1

    goto :goto_0

    :cond_2
    move v1, p0

    .line 54
    :goto_1
    if-nez v1, :cond_3

    .line 55
    return-object p1

    .line 58
    :cond_3
    new-instance v1, Lorg/json/JSONObject;

    invoke-direct {v1, v0}, Lorg/json/JSONObject;-><init>(Ljava/lang/String;)V

    .line 59
    nop

    .line 60
    move v0, p0

    move v2, v0

    :goto_2
    sget-object v4, Lcom/exvius/local/FriendExPatch;->FRIEND_LIST_KEYS:[Ljava/lang/String;

    array-length v4, v4

    if-ge v0, v4, :cond_a

    .line 61
    sget-object v4, Lcom/exvius/local/FriendExPatch;->FRIEND_LIST_KEYS:[Ljava/lang/String;

    aget-object v4, v4, v0

    invoke-virtual {v1, v4}, Lorg/json/JSONObject;->optJSONArray(Ljava/lang/String;)Lorg/json/JSONArray;

    move-result-object v4

    .line 62
    if-nez v4, :cond_4

    .line 63
    goto :goto_6

    .line 65
    :cond_4
    invoke-virtual {v4}, Lorg/json/JSONArray;->length()I

    move-result v5

    .line 66
    move v6, p0

    :goto_3
    if-ge v6, v5, :cond_9

    .line 67
    invoke-virtual {v4, v6}, Lorg/json/JSONArray;->optJSONObject(I)Lorg/json/JSONObject;

    move-result-object v7

    .line 68
    if-eqz v7, :cond_8

    const-string v8, "3HriTp6B"

    invoke-virtual {v7, v8}, Lorg/json/JSONObject;->has(Ljava/lang/String;)Z

    move-result v8

    if-nez v8, :cond_5

    .line 69
    goto :goto_5

    .line 71
    :cond_5
    const-string v2, "f8vk4JrD"

    const-string v8, "3"

    invoke-virtual {v7, v2, v8}, Lorg/json/JSONObject;->put(Ljava/lang/String;Ljava/lang/Object;)Lorg/json/JSONObject;

    .line 72
    const-string v2, "B6H34Mea"

    const-string v8, ""

    invoke-virtual {v7, v2, v8}, Lorg/json/JSONObject;->optString(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v2

    .line 73
    invoke-virtual {v2}, Ljava/lang/String;->length()I

    move-result v8
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    if-lez v8, :cond_7

    .line 75
    :try_start_1
    invoke-static {v2}, Ljava/lang/Integer;->parseInt(Ljava/lang/String;)I

    move-result v2

    const/16 v8, 0x78

    if-le v2, v8, :cond_6

    .line 76
    const-string v2, "P8S2IV7C"

    const-string v8, "10"

    invoke-virtual {v7, v2, v8}, Lorg/json/JSONObject;->put(Ljava/lang/String;Ljava/lang/Object;)Lorg/json/JSONObject;
    :try_end_1
    .catch Ljava/lang/NumberFormatException; {:try_start_1 .. :try_end_1} :catch_0
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    .line 79
    :cond_6
    goto :goto_4

    .line 78
    :catch_0
    move-exception v2

    .line 81
    :cond_7
    :goto_4
    move v2, v3

    .line 66
    :cond_8
    :goto_5
    add-int/lit8 v6, v6, 0x1

    goto :goto_3

    .line 60
    :cond_9
    :goto_6
    add-int/lit8 v0, v0, 0x1

    goto :goto_2

    .line 84
    :cond_a
    if-nez v2, :cond_b

    .line 85
    return-object p1

    .line 87
    :cond_b
    :try_start_2
    invoke-virtual {v1}, Lorg/json/JSONObject;->toString()Ljava/lang/String;

    move-result-object p0

    sget-object v0, Ljava/nio/charset/StandardCharsets;->UTF_8:Ljava/nio/charset/Charset;

    invoke-virtual {p0, v0}, Ljava/lang/String;->getBytes(Ljava/nio/charset/Charset;)[B

    move-result-object p0
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    return-object p0

    .line 88
    :catchall_0
    move-exception p0

    .line 89
    return-object p1

    .line 43
    :cond_c
    :goto_7
    return-object p1
.end method
